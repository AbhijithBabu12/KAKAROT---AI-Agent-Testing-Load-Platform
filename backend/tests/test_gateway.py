import asyncio
import pytest

from app.llm.exceptions import (
    LLMAuthenticationError,
    LLMConfigurationError,
    LLMRateLimitError,
    LLMTemporaryError,
)
from app.llm.gateway import LLMGateway
from app.llm.retry import RetryManager
from app.schemas.llm import LLMMessage, LLMRequest, LLMResponse


class MockProvider:
    def __init__(self, name: str, behavior: str = "success"):
        self.name = name
        self.behavior = behavior
        self.call_count = 0
        self.started = asyncio.Event()

    async def generate(self, request: LLMRequest) -> LLMResponse:
        self.call_count += 1
        self.started.set()

        if self.behavior == "failure":
            raise LLMTemporaryError(f"{self.name} temporary failure")
        if self.behavior == "rate_limit":
            raise LLMRateLimitError(f"{self.name} rate limit", status_code=429, retry_after="0")
        if self.behavior == "auth_error":
            raise LLMAuthenticationError("Invalid API key", status_code=401)
        if self.behavior == "config_error":
            raise LLMConfigurationError("Invalid model configuration")
        if self.behavior == "unexpected":
            raise ValueError("Unexpected provider error")
        if self.behavior == "wait":
            await asyncio.Event().wait()

        return LLMResponse(
            provider=self.name,
            model="mock-model",
            content=f"Response from {self.name}",
            prompt_tokens=10,
            completion_tokens=5,
            total_tokens=15,
        )


def create_request(provider: str | None = None) -> LLMRequest:
    return LLMRequest(
        messages=[LLMMessage(role="user", content="Hello Kakarot")],
        provider=provider,
    )


def create_gateway(providers: dict, retries: int = 0) -> LLMGateway:
    return LLMGateway(
        providers=providers,
        default_provider="groq",
        fallback_providers=["openrouter"],
        retry_manager=RetryManager(
            max_retries=retries,
            initial_delay=0,
            max_delay=0,
            jitter=False,
        ),
    )


async def test_successful_request():
    groq = MockProvider("groq")
    gateway = create_gateway({"groq": groq})

    response = await gateway.generate(create_request())

    assert response.provider == "groq"
    assert response.fallback_used is False
    assert groq.call_count == 1

    metrics = await gateway.request_metrics.get_metrics()
    assert metrics["total_requests"] == 1
    assert metrics["successful_requests"] == 1
    assert metrics["failed_requests"] == 0
    assert metrics["total_provider_attempts"] == 1
    assert metrics["total_fallbacks"] == 0


async def test_whitespace_provider_uses_default_routing():
    groq = MockProvider("groq")
    gateway = create_gateway({"groq": groq})

    response = await gateway.generate(create_request(provider="   "))
    assert response.provider == "groq"
    assert groq.call_count == 1


async def test_provider_retries_exhausted():
    groq = MockProvider("groq", behavior="failure")
    gateway = create_gateway({"groq": groq}, retries=2)

    with pytest.raises(LLMTemporaryError):
        await gateway.generate(create_request())

    assert groq.call_count == 3

    metrics = await gateway.request_metrics.get_metrics()
    assert metrics["total_requests"] == 1
    assert metrics["failed_requests"] == 1
    assert metrics["total_provider_attempts"] == 3
    assert metrics["failed_provider_attempts"] == 3


async def test_automatic_fallback():
    groq = MockProvider("groq", behavior="failure")
    openrouter = MockProvider("openrouter")
    gateway = create_gateway({"groq": groq, "openrouter": openrouter}, retries=1)

    response = await gateway.generate(create_request())

    assert response.provider == "openrouter"
    assert response.fallback_used is True
    assert groq.call_count == 2
    assert openrouter.call_count == 1

    metrics = await gateway.request_metrics.get_metrics()
    assert metrics["successful_requests"] == 1
    assert metrics["total_provider_attempts"] == 3
    assert metrics["failed_provider_attempts"] == 2
    assert metrics["total_fallbacks"] == 1


async def test_open_circuit_skips_provider():
    groq = MockProvider("groq")
    openrouter = MockProvider("openrouter")
    gateway = create_gateway({"groq": groq, "openrouter": openrouter})

    for _ in range(3):
        await gateway.health_monitor.record_failure("groq")

    response = await gateway.generate(create_request())

    assert response.provider == "openrouter"
    assert groq.call_count == 0
    assert openrouter.call_count == 1


async def test_explicit_provider_no_fallback():
    groq = MockProvider("groq", behavior="failure")
    openrouter = MockProvider("openrouter")
    gateway = create_gateway({"groq": groq, "openrouter": openrouter}, retries=0)

    with pytest.raises(LLMTemporaryError):
        await gateway.generate(create_request(provider="groq"))

    assert groq.call_count == 1
    assert openrouter.call_count == 0


async def test_explicit_unconfigured_provider_records_failure():
    groq = MockProvider("groq")
    gateway = create_gateway({"groq": groq})

    with pytest.raises(LLMConfigurationError):
        await gateway.generate(create_request(provider="gemini"))

    metrics = await gateway.request_metrics.get_metrics()
    assert metrics["total_requests"] == 1
    assert metrics["failed_requests"] == 1


async def test_unexpected_exception_releases_probe():
    groq = MockProvider("groq", behavior="unexpected")
    gateway = create_gateway({"groq": groq})
    gateway.health_monitor.cooldown_seconds = 0

    for _ in range(3):
        await gateway.health_monitor.record_failure("groq")

    with pytest.raises(ValueError):
        await gateway.generate(create_request())

    status = await gateway.health_monitor.get_status("groq")
    assert status["circuit_state"] == "half_open"
    assert status["probe_in_progress"] is False


async def test_cancelled_request_releases_probe():
    groq = MockProvider("groq", behavior="wait")
    gateway = create_gateway({"groq": groq})
    gateway.health_monitor.cooldown_seconds = 0

    for _ in range(3):
        await gateway.health_monitor.record_failure("groq")

    task = asyncio.create_task(gateway.generate(create_request()))
    await groq.started.wait()
    task.cancel()

    with pytest.raises(asyncio.CancelledError):
        await task

    status = await gateway.health_monitor.get_status("groq")
    assert status["circuit_state"] == "half_open"
    assert status["probe_in_progress"] is False


async def test_authentication_and_configuration_errors_do_not_fallback():
    for behavior, exc_cls in [
        ("auth_error", LLMAuthenticationError),
        ("config_error", LLMConfigurationError),
    ]:
        groq = MockProvider("groq", behavior=behavior)
        openrouter = MockProvider("openrouter")
        gateway = create_gateway({"groq": groq, "openrouter": openrouter}, retries=2)

        with pytest.raises(exc_cls):
            await gateway.generate(create_request())

        assert groq.call_count == 1
        assert openrouter.call_count == 0


async def test_authentication_error_releases_recovery_probe():
    groq = MockProvider("groq", behavior="auth_error")
    gateway = create_gateway({"groq": groq}, retries=2)
    gateway.health_monitor.cooldown_seconds = 0

    for _ in range(3):
        await gateway.health_monitor.record_failure("groq")

    with pytest.raises(LLMAuthenticationError):
        await gateway.generate(create_request())

    status = await gateway.health_monitor.get_status("groq")
    assert status["circuit_state"] == "half_open"
    assert status["probe_in_progress"] is False
    assert groq.call_count == 1
