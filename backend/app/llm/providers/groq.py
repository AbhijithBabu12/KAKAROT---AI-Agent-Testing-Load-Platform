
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


class GroqProvider(BaseLLMProvider):

    BASE_URL = "https://api.groq.com/openai/v1/chat/completions"

    def __init__(
        self,
        api_key: str | None,
        model: str,
        client: httpx.AsyncClient,
    ):
        if not api_key:
            raise LLMConfigurationError(
                "Groq API key is not configured"
            )

        self.api_key = api_key
        self.model = model
        self.client = client

    async def generate(
        self,
        request: LLMRequest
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
        }

        if request.response_format == "json_object":
            payload["response_format"] = {"type": "json_object"}

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        try:
            response = await self.client.post(
                self.BASE_URL,
                json=payload,
                headers=headers,
            )

            if response.status_code == 429:
                raise LLMRateLimitError(
                    "Groq rate limit exceeded",
                    status_code=429,
                    retry_after=response.headers.get("Retry-After"),
                )

            if response.status_code in (401, 403):
                raise LLMAuthenticationError(
                    "Groq authentication failed",
                    status_code=response.status_code,
                )

            response.raise_for_status()

            data = response.json()

            content = data["choices"][0]["message"]["content"]
            usage = data.get("usage", {})

            return LLMResponse(
                provider="groq",
                model=data.get("model", selected_model),
                content=content or "",
                prompt_tokens=usage.get("prompt_tokens"),
                completion_tokens=usage.get("completion_tokens"),
                total_tokens=usage.get("total_tokens"),
            )

        except httpx.TimeoutException as exc:
            raise LLMTemporaryError(
                "Groq request timed out"
            ) from exc

        except httpx.HTTPStatusError as exc:
            
            status_code = exc.response.status_code
            
            if is_transient_http_status(status_code):
                raise LLMTemporaryError(
                    "Groq server temporarily unavailable",
                    status_code=status_code,
                ) from exc
            
            raise LLMProviderError(
                "Groq API request failed",
                status_code=exc.response.status_code,
            ) from exc

        except (KeyError, IndexError, ValueError) as exc:
            raise LLMProviderError(
                "Invalid response received from Groq"
            ) from exc

        except httpx.RequestError as exc:
            raise LLMTemporaryError(
                "Could not connect to Groq"
            ) from exc
