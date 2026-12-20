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


class OpenRouterProvider(BaseLLMProvider):

    BASE_URL = "https://openrouter.ai/api/v1/chat/completions"

    def __init__(
        self,
        api_key: str | None,
        model: str,
        client: httpx.AsyncClient,
    ):
        if not api_key:
            raise LLMConfigurationError(
                "OpenRouter API key is not configured"
            )

        self.api_key = api_key
        self.model = model
        self.client = client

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
            "max_tokens": request.max_tokens,
        }

        if request.response_format == "json_object":
            payload["response_format"] = {"type": "json_object"}

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "X-OpenRouter-Title": "Kakarot",
        }

        try:
            response = await self.client.post(
                self.BASE_URL,
                json=payload,
                headers=headers,
            )

            if response.status_code == 429:
                raise LLMRateLimitError(
                    "OpenRouter rate limit exceeded",
                    status_code=429,
                    retry_after=response.headers.get("Retry-After"),
                )

            if response.status_code in (401, 403):
                raise LLMAuthenticationError(
                    "OpenRouter authentication failed",
                    status_code=response.status_code,
                )

            response.raise_for_status()

            data = response.json()

            # OpenRouter can also report generation errors
            # inside an otherwise successful HTTP response.
            if data.get("error"):
                error = data["error"]
                raise LLMProviderError(
                    error.get(
                        "message",
                        "OpenRouter generation failed",
                    ),
                    status_code=error.get("code"),
                )

            choice = data["choices"][0]
            message = choice.get("message", {})

            # Extract generated content
            content = message.get("content")
            if isinstance(content, str):
                generated_text = content
            elif isinstance(content, list):
                # Support structured text content blocks
                text_parts = []
                for part in content:
                    if isinstance(part, str):
                        text_parts.append(part)
                    elif isinstance(part, dict):
                        if part.get("type") in ("text", "output_text"):
                            text = part.get("text")
                            if isinstance(text, str):
                                text_parts.append(text)
                generated_text = "\n".join(text_parts)
            else:
                generated_text = ""

            # Detect responses that contain no usable text.
            if not generated_text.strip():
                finish_reason = choice.get("finish_reason")
                if message.get("tool_calls"):
                    reason = "Model returned tool calls instead of text"
                elif message.get("refusal"):
                    reason = "Model returned a refusal without text content"
                elif finish_reason == "length":
                    reason = (
                        "Model exhausted its output token budget "
                        "before producing final text"
                    )
                else:
                    reason = (
                        "Model returned no usable text content. "
                        f"Finish reason: {finish_reason}"
                    )
                raise LLMProviderError(
                    f"OpenRouter: {reason}. "
                    f"Message keys: {list(message.keys())}"
                )

            usage = data.get("usage", {})

            return LLMResponse(
                provider="openrouter",
                model=data.get("model", selected_model),
                content=generated_text,
                prompt_tokens=usage.get("prompt_tokens"),
                completion_tokens=usage.get("completion_tokens"),
                total_tokens=usage.get("total_tokens"),
            )

        except LLMProviderError:
            raise

        except httpx.TimeoutException as exc:
            raise LLMTemporaryError(
                "OpenRouter request timed out"
            ) from exc

        except httpx.HTTPStatusError as exc:
            status_code = exc.response.status_code
            if is_transient_http_status(status_code):
                raise LLMTemporaryError(
                    "OpenRouter server temporarily unavailable",
                    status_code=status_code,
                ) from exc
            raise LLMProviderError(
                "OpenRouter API request failed",
                status_code=status_code,
            ) from exc

        except (KeyError, IndexError, ValueError) as exc:
            raise LLMProviderError(
                "Invalid response received from OpenRouter"
            ) from exc

        except httpx.RequestError as exc:
            raise LLMTemporaryError(
                "Could not connect to OpenRouter"
            ) from exc
