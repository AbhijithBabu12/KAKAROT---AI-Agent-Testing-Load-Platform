import asyncio
from dataclasses import dataclass
import logging
import time
from typing import Any, Callable, Generic, TypeVar

from pydantic import BaseModel

from app.core.request_context import get_request_id
from app.llm.base import BaseLLMProvider
from app.llm.exceptions import (
    LLMAuthenticationError,
    LLMConfigurationError,
    LLMProviderError,
    LLMRateLimitError,
    LLMStructuredOutputError,
    LLMTemporaryError,
)
from app.llm.health import ProviderHealthMonitor
from app.llm.metrics import LLMMetricsCollector
from app.llm.request_metrics import RequestMetricsCollector
from app.llm.retry import RetryManager
from app.llm.structured import (
    build_schema_instruction,
    extract_json_value,
    validate_json_against_model,
)
from app.schemas.llm import LLMMessage, LLMRequest, LLMResponse

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)
V = TypeVar("V")


@dataclass
class StructuredOutput(Generic[T]):
    """Container pairing a validated Pydantic model with the raw LLM response."""

    data: T
    response: LLMResponse


class ProviderAttemptError(Exception):
    def __init__(self, original_error: Exception, attempts: int):
        self.original_error = original_error
        self.attempts = attempts
        super().__init__(str(original_error))


class LLMGateway:

    def __init__(
        self,
        providers: dict[str, BaseLLMProvider],
        default_provider: str,
        fallback_providers: list[str] | None = None,
        retry_manager: RetryManager | None = None,
        failure_threshold: int = 3,
        cooldown_seconds: int = 30,
    ):
        self.providers = providers
        self.default_provider = default_provider.lower()

        self.fallback_providers = [
            name.strip().lower()
            for name in (fallback_providers or [])
            if name.strip()
        ]

        self.health_monitor = ProviderHealthMonitor(
            providers=list(self.providers.keys()),
            failure_threshold=failure_threshold,
            cooldown_seconds=cooldown_seconds,
        )

        self.retry_manager = retry_manager or RetryManager()

        self.metrics = LLMMetricsCollector(
            providers=list(self.providers.keys())
        )

        self.request_metrics = RequestMetricsCollector()

    async def _record_failed_request(
        self,
        request_start: float,
        provider_attempts: int,
        failed_attempts: int,
        fallback_used: bool = False,
    ) -> None:
        await self.request_metrics.record_request(
            success=False,
            provider_attempts=provider_attempts,
            failed_attempts=failed_attempts,
            latency_ms=(time.perf_counter() - request_start) * 1000,
            fallback_used=fallback_used,
        )

    async def _generate_with_retry(
        self,
        provider_name: str,
        provider: BaseLLMProvider,
        request: LLMRequest,
        fallback: bool = False,
        request_id: str | None = None,
    ) -> tuple[LLMResponse, int]:
        start_time = time.perf_counter()
        provider_attempts = 0
        rid = request_id or "-"

        for attempt in range(self.retry_manager.max_retries + 1):
            attempt_start = time.perf_counter()

            try:
                logger.info(
                    "LLM request %s | Provider %s attempt %s",
                    rid,
                    provider_name,
                    attempt + 1,
                )

                provider_attempts += 1
                response = await provider.generate(request)

                attempt_latency = (
                    time.perf_counter() - attempt_start
                ) * 1000

                # Record successful provider attempt.
                await self.metrics.record_request(
                    provider=provider_name,
                    latency_ms=attempt_latency,
                    success=True,
                    prompt_tokens=response.prompt_tokens or 0,
                    completion_tokens=response.completion_tokens or 0,
                    retry_count=int(attempt > 0),
                    fallback=fallback and attempt == 0,
                )

                # Total elapsed time includes retry delays.
                total_latency = (
                    time.perf_counter() - start_time
                ) * 1000

                response.latency_ms = round(total_latency, 2)
                response.retry_count = attempt

                return response, provider_attempts

            except (LLMRateLimitError, LLMTemporaryError) as exc:
                attempt_latency = (
                    time.perf_counter() - attempt_start
                ) * 1000

                # Record failed attempt.
                await self.metrics.record_request(
                    provider=provider_name,
                    latency_ms=attempt_latency,
                    success=False,
                    retry_count=int(attempt > 0),
                    fallback=fallback and attempt == 0,
                )

                # No retries remaining.
                if attempt >= self.retry_manager.max_retries:
                    raise ProviderAttemptError(
                        original_error=exc,
                        attempts=provider_attempts,
                    ) from exc

                await self.retry_manager.wait(
                    attempt=attempt + 1,
                    retry_after=exc.retry_after,
                )

            except LLMProviderError as exc:
                attempt_latency = (
                    time.perf_counter() - attempt_start
                ) * 1000

                await self.metrics.record_request(
                    provider=provider_name,
                    latency_ms=attempt_latency,
                    success=False,
                    fallback=fallback,
                )

                raise ProviderAttemptError(
                    original_error=exc,
                    attempts=provider_attempts,
                ) from exc

        raise ProviderAttemptError(
            original_error=LLMTemporaryError(
                f"{provider_name} failed after retries"
            ),
            attempts=provider_attempts,
        )

    async def generate(
        self,
        request: LLMRequest,
    ) -> LLMResponse:
        request_id = get_request_id()
        request_start = time.perf_counter()
        total_provider_attempts = 0
        total_failed_attempts = 0
        fallback_used = False

        # Determine whether the provider was explicitly selected.
        requested_provider = (
            request.provider.strip().lower()
            if request.provider and request.provider.strip()
            else None
        )
        explicit_provider = requested_provider is not None

        if requested_provider is not None:
            provider_order = [requested_provider]
        else:
            provider_order = list(dict.fromkeys([
                self.default_provider,
                *self.fallback_providers,
            ]))

        last_error = None

        for provider_name in provider_order:
            provider = self.providers.get(provider_name)

            if provider is None:
                if explicit_provider:
                    await self._record_failed_request(
                        request_start,
                        total_provider_attempts,
                        total_failed_attempts,
                    )
                    raise LLMConfigurationError(
                        f"Provider '{provider_name}' is not configured"
                    )
                continue

            # Ask the circuit breaker for permission.
            permitted = await self.health_monitor.acquire_permission(
                provider_name
            )

            if not permitted:
                logger.warning(
                    "Skipping unavailable provider: %s",
                    provider_name,
                )
                if explicit_provider:
                    await self._record_failed_request(
                        request_start,
                        total_provider_attempts,
                        total_failed_attempts,
                    )
                    raise LLMTemporaryError(
                        f"Provider '{provider_name}' is temporarily unavailable (circuit open)"
                    )
                continue

            try:
                if (
                    not explicit_provider
                    and provider_name != self.default_provider
                ):
                    fallback_used = True

                response, provider_attempts = await self._generate_with_retry(
                    provider_name,
                    provider,
                    request,
                    fallback=(
                        not explicit_provider
                        and provider_name != self.default_provider
                    ),
                    request_id=request_id,
                )

                total_provider_attempts += provider_attempts

                await self.health_monitor.record_success(
                    provider_name
                )

                fallback_used = (
                    not explicit_provider
                    and provider_name != self.default_provider
                )

                await self.request_metrics.record_request(
                    success=True,
                    provider_attempts=total_provider_attempts,
                    failed_attempts=total_failed_attempts,
                    latency_ms=(time.perf_counter() - request_start) * 1000,
                    fallback_used=fallback_used,
                )

                response.fallback_used = fallback_used

                return response

            except ProviderAttemptError as attempt_exc:
                provider_attempts = attempt_exc.attempts
                total_provider_attempts += provider_attempts
                total_failed_attempts += provider_attempts

                exc = attempt_exc.original_error

                # Authentication, setup, and output-validation errors are
                # request-wide. Other provider errors may be specific to the
                # selected API/model and should fall through to the next one.
                if isinstance(
                    exc,
                    (
                        LLMAuthenticationError,
                        LLMConfigurationError,
                        LLMStructuredOutputError,
                    ),
                ):
                    await self.health_monitor.release_probe(
                        provider_name
                    )
                    await self._record_failed_request(
                        request_start,
                        total_provider_attempts,
                        total_failed_attempts,
                        fallback_used,
                    )
                    raise exc

                await self.health_monitor.record_failure(provider_name)
                last_error = exc
                logger.warning(
                    "Provider %s failed with %s (HTTP %s); "
                    "trying next configured provider",
                    provider_name,
                    type(exc).__name__,
                    getattr(exc, "status_code", None) or "n/a",
                )
                if explicit_provider:
                    await self._record_failed_request(
                        request_start,
                        total_provider_attempts,
                        total_failed_attempts,
                        fallback_used,
                    )
                    raise exc
                continue

            except LLMProviderError:
                await self.health_monitor.release_probe(provider_name)
                await self._record_failed_request(
                    request_start,
                    total_provider_attempts,
                    total_failed_attempts,
                    fallback_used,
                )
                raise

            except asyncio.CancelledError:
                await self.health_monitor.release_probe(provider_name)
                raise

            except Exception:
                await self.health_monitor.release_probe(provider_name)
                await self._record_failed_request(
                    request_start,
                    total_provider_attempts,
                    total_failed_attempts,
                    fallback_used,
                )
                raise

        await self._record_failed_request(
            request_start,
            total_provider_attempts,
            total_failed_attempts,
            fallback_used,
        )

        if last_error:
            raise last_error

        raise LLMConfigurationError(
            "No healthy LLM providers are currently available"
        )

    async def _generate_with_json_fallback(
        self,
        request: LLMRequest,
    ) -> LLMResponse:
        """Call generate() with json_object mode, falling back to text if rejected as 400."""
        try:
            return await self.generate(request)
        except LLMProviderError as exc:
            is_non_retryable_client_error = (
                exc.status_code == 400
                and not isinstance(
                    exc,
                    (
                        LLMAuthenticationError,
                        LLMConfigurationError,
                        LLMRateLimitError,
                        LLMTemporaryError,
                    ),
                )
            )
            if request.response_format == "json_object" and is_non_retryable_client_error:
                logger.warning(
                    "Provider rejected json_object response_format (HTTP 400); retrying in text mode"
                )
                fallback_request = request.model_copy(
                    update={"response_format": "text"}
                )
                return await self.generate(fallback_request)
            raise

    async def _generate_json_with_repair(
        self,
        request: LLMRequest,
        schema: dict[str, Any],
        validator: Callable[[str], V],
        max_repair_attempts: int = 1,
    ) -> tuple[V, LLMResponse]:
        """Generate JSON matching a schema, running repair turns on validation failure."""
        schema_message = LLMMessage(
            role="system",
            content=build_schema_instruction(schema),
        )
        messages = [schema_message, *request.messages]
        current_request = request.model_copy(
            update={
                "messages": messages,
                "response_format": "json_object",
            }
        )

        last_error: LLMStructuredOutputError | None = None
        total_attempts = max(0, max_repair_attempts) + 1

        for attempt in range(total_attempts):
            response = await self._generate_with_json_fallback(current_request)
            try:
                parsed = validator(response.content)
                return parsed, response
            except LLMStructuredOutputError as exc:
                last_error = exc
                if attempt + 1 >= total_attempts:
                    raise
                logger.warning(
                    "Structured output validation failed (attempt %s/%s); requesting repair: %s",
                    attempt + 1,
                    total_attempts,
                    exc,
                )
                repair_messages = [
                    *current_request.messages,
                    LLMMessage(role="assistant", content=response.content),
                    LLMMessage(
                        role="user",
                        content=(
                            f"Your previous response was invalid: {exc}. "
                            "Return ONLY corrected valid JSON matching the schema."
                        ),
                    ),
                ]
                current_request = current_request.model_copy(
                    update={"messages": repair_messages}
                )

        raise last_error or LLMStructuredOutputError("Structured output generation failed")

    async def generate_structured(
        self,
        request: LLMRequest,
        output_schema: type[T],
        max_repair_attempts: int = 1,
    ) -> StructuredOutput[T]:
        """Generate and validate a response against a Pydantic BaseModel."""
        data, response = await self._generate_json_with_repair(
            request=request,
            schema=output_schema.model_json_schema(),
            validator=lambda text: validate_json_against_model(text, output_schema),
            max_repair_attempts=max_repair_attempts,
        )
        return StructuredOutput(data=data, response=response)

    async def generate_structured_json(
        self,
        request: LLMRequest,
        json_schema: dict[str, Any],
        max_repair_attempts: int = 1,
    ) -> tuple[Any, LLMResponse]:
        """Generate and parse JSON using an explicit JSON Schema dict."""
        return await self._generate_json_with_repair(
            request=request,
            schema=json_schema,
            validator=extract_json_value,
            max_repair_attempts=max_repair_attempts,
        )

    async def get_provider_health(self):
        health = {}

        for provider in self.providers:
            health[provider] = (
                await self.health_monitor.get_status(provider)
            )

        return health
