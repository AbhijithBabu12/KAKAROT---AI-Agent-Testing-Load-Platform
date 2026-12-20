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


class GeminiProvider(BaseLLMProvider):

    BASE_URL = (
        "https://generativelanguage.googleapis.com/v1beta/models"
    )

    def __init__(
        self,
        api_key: str | None,
        model: str,
        client: httpx.AsyncClient,
    ):

        if not api_key:
            raise LLMConfigurationError(
                "Google AI Studio API key is not configured"
            )

        self.api_key = api_key
        self.model = model
        self.client = client

    async def generate(
        self,
        request: LLMRequest,
    ) -> LLMResponse:

        selected_model = request.model or self.model

        endpoint = (
            f"{self.BASE_URL}/{selected_model}:generateContent"
        )

        # Extract system instruction
        system_instruction = None
        contents = []

        for message in request.messages:

            if message.role == "system":
                if system_instruction is None:
                    system_instruction = []

                system_instruction.append(message.content)

            else:
                role = (
                    "model"
                    if message.role == "assistant"
                    else "user"
                )

                contents.append({
                    "role": role,
                    "parts": [
                        {"text": message.content}
                    ],
                })

        generation_config: dict[str, object] = {
            "temperature": request.temperature,
            "maxOutputTokens": request.max_tokens,
        }
        if request.response_format == "json_object":
            generation_config["responseMimeType"] = "application/json"

        payload = {
            "contents": contents,
            "generationConfig": generation_config,
        }

        if system_instruction:
            payload["systemInstruction"] = {
                "parts": [
                    {"text": instruction}
                    for instruction in system_instruction
                ]
            }

        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self.api_key,
        }

        try:

            response = await self.client.post(
                endpoint,
                json=payload,
                headers=headers,
            )

            if response.status_code == 429:
                raise LLMRateLimitError(
                    "Gemini rate limit exceeded",
                    status_code=429,
                    retry_after=response.headers.get("Retry-After"),
                )

            if response.status_code in (401, 403):
                raise LLMAuthenticationError(
                    "Gemini authentication failed",
                    status_code=response.status_code,
                )

            response.raise_for_status()

            data = response.json()

            candidates = data.get("candidates", [])

            if not candidates:
                raise LLMProviderError(
                    "Gemini returned no candidates. "
                    f"Prompt feedback: {data.get('promptFeedback')}"
                )

            candidate = candidates[0]
            parts = candidate.get("content", {}).get("parts", [])

            generated_text = "\n".join(
                part["text"]
                for part in parts
                if isinstance(part.get("text"), str)
                and not part.get("thought", False)
            )

            if not generated_text.strip():
                raise LLMProviderError(
                    "Gemini returned no text content. "
                    f"Finish reason: {candidate.get('finishReason')}"
                )

            usage = data.get("usageMetadata", {})

            prompt_tokens = usage.get("promptTokenCount")
            completion_tokens = usage.get("candidatesTokenCount")

            total_tokens = usage.get("totalTokenCount")

            return LLMResponse(
                provider="gemini",
                model=selected_model,
                content=generated_text,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=total_tokens,
            )

        except LLMProviderError:
            raise

        except httpx.TimeoutException as exc:
            raise LLMTemporaryError(
                "Gemini request timed out"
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
                        f"Gemini server temporarily unavailable. "
                        f"Details: {error_body}"
                    ),
                    status_code=status_code,
                ) from exc

            raise LLMProviderError(
                message=(
                    f"Gemini API failed: "
                    f"HTTP {status_code}. Details: {error_body}"
                ),
                status_code=status_code,
            ) from exc

        except (KeyError, IndexError, ValueError) as exc:
            raise LLMProviderError(
                "Invalid response received from Gemini"
            ) from exc

        except httpx.RequestError as exc:
            raise LLMTemporaryError(
                "Could not connect to Gemini"
            ) from exc
