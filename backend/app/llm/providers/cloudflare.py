import httpx

from app.llm.base import BaseLLMProvider
from app.llm.exceptions import (
    LLMProviderError,
    LLMRateLimitError,
    LLMAuthenticationError,
    LLMConfigurationError,
    LLMTemporaryError,
    is_transient_http_status,
)
from app.schemas.llm import LLMRequest, LLMResponse


class CloudflareProvider(BaseLLMProvider):

    BASE_URL = (
        "https://api.cloudflare.com/client/v4/accounts"
    )

    def __init__(
        self,
        account_id: str | None,
        api_token: str | None,
        model: str,
        client: httpx.AsyncClient,
    ):

        if not account_id or not api_token:
            raise LLMConfigurationError(
                "Cloudflare credentials are not configured"
            )

        self.account_id = account_id
        self.api_token = api_token
        self.model = model
        self.client = client

        self.endpoint = (
            f"{self.BASE_URL}/{account_id}"
            "/ai/v1/chat/completions"
        )

    async def generate(
        self,
        request: LLMRequest,
    ) -> LLMResponse:

        selected_model = request.model or self.model

        payload = {
            "model": selected_model,
            "messages": [
                message.model_dump()
                for message in request.messages
            ],
            "temperature": request.temperature,
            "max_completion_tokens": request.max_tokens,
            # Disable Gemma 4's Internal thinking mode
            "chat_template_kwargs": {
                "enable_thinking": False
            },
        }

        if request.response_format == "json_object":
            payload["response_format"] = {"type": "json_object"}

        headers = {
            "Authorization": f"Bearer {self.api_token}",
            "Content-Type": "application/json",
        }

        try:
            response = await self.client.post(
                self.endpoint,
                json=payload,
                headers=headers,
            )

            if response.status_code == 429:
                raise LLMRateLimitError(
                    "Cloudflare rate limit exceeded",
                    status_code=429,
                    retry_after=response.headers.get("Retry-After"),
                )

            if response.status_code in (401, 403):
                raise LLMAuthenticationError(
                    "Cloudflare authentication failed",
                    status_code=response.status_code,
                )

            response.raise_for_status()

            data = response.json()

            # Check Cloudflare API-level errors
            if data.get("success") is False:
                errors = data.get("errors", [])

                message = (
                    errors[0].get("message")
                    if errors
                    else "Cloudflare inference failed"
                )

                raise LLMProviderError(message)

            # Extract OpenAI-compatible response
            choice = data["choices"][0]
            message = choice.get("message", {})
            content = message.get("content")

            if not isinstance(content, str) or not content.strip():
                raise LLMProviderError(
                    f"Cloudflare returned empty content. "
                    f"Model: {selected_model}. "
                    f"Message keys: {list(message.keys())}. "
                    f"Finish reason: {choice.get('finish_reason')}"
                )

            usage = data.get("usage", {})

            return LLMResponse(
                provider="cloudflare",
                model=data.get("model", selected_model),
                content=content,
                prompt_tokens=usage.get("prompt_tokens"),
                completion_tokens=usage.get("completion_tokens"),
                total_tokens=usage.get("total_tokens"),
            )

        except LLMProviderError:
            raise

        except httpx.TimeoutException as exc:
            raise LLMTemporaryError(
                "Cloudflare request timed out"
            ) from exc

        except httpx.HTTPStatusError as exc:
            status_code = exc.response.status_code
            try:
                error_body = exc.response.json()
            except ValueError:
                error_body = exc.response.text[:1000]

            if is_transient_http_status(status_code):
                raise LLMTemporaryError(
                    message=(
                        f"Cloudflare server temporarily unavailable. "
                        f"Details: {error_body}"
                    ),
                    status_code=status_code,
                ) from exc

            raise LLMProviderError(
                message=(
                    f"Cloudflare API failed: "
                    f"HTTP {status_code}. Details: {error_body}"
                ),
                status_code=status_code,
            ) from exc

        except (KeyError, IndexError, ValueError) as exc:
            raise LLMProviderError(
                "Invalid response received from Cloudflare"
            ) from exc

        except httpx.RequestError as exc:
            raise LLMTemporaryError(
                "Could not connect to Cloudflare"
            ) from exc
