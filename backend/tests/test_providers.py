import json

import httpx
import pytest

from app.llm.exceptions import (
    LLMAuthenticationError,
    LLMConfigurationError,
    LLMRateLimitError,
    LLMTemporaryError,
)
from app.llm.providers.cloudflare import CloudflareProvider
from app.llm.providers.gemini import GeminiProvider
from app.llm.providers.groq import GroqProvider
from app.llm.providers.openrouter import OpenRouterProvider
from app.schemas.llm import LLMMessage, LLMRequest


def make_request(response_format: str = "text") -> LLMRequest:
    return LLMRequest(
        messages=[
            LLMMessage(role="system", content="Be concise"),
            LLMMessage(role="user", content="Hello"),
        ],
        response_format=response_format,
    )


def test_provider_missing_credentials_raise_configuration_error():
    client = httpx.AsyncClient()
    with pytest.raises(LLMConfigurationError):
        GroqProvider(api_key=None, model="m", client=client)
    with pytest.raises(LLMConfigurationError):
        OpenRouterProvider(api_key="", model="m", client=client)
    with pytest.raises(LLMConfigurationError):
        CloudflareProvider(account_id=None, api_token="t", model="m", client=client)
    with pytest.raises(LLMConfigurationError):
        GeminiProvider(api_key=None, model="m", client=client)


async def test_groq_provider_success_and_json_mode():
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["payload"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(
            200,
            json={
                "model": "groq-m",
                "choices": [{"message": {"content": '{"ok":true}'}}],
                "usage": {"prompt_tokens": 5, "completion_tokens": 3, "total_tokens": 8},
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = GroqProvider(api_key="key", model="groq-m", client=client)
        res = await provider.generate(make_request(response_format="json_object"))

    assert captured["payload"]["response_format"] == {"type": "json_object"}
    assert res.provider == "groq"
    assert res.content == '{"ok":true}'
    assert res.total_tokens == 8


async def test_openrouter_provider_success_and_error_mapping():
    def ok_handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content.decode("utf-8"))
        assert payload["response_format"] == {"type": "json_object"}
        return httpx.Response(
            200,
            json={
                "model": "or-m",
                "choices": [{"message": {"content": "ok"}}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(ok_handler)) as client:
        provider = OpenRouterProvider(api_key="key", model="or-m", client=client)
        res = await provider.generate(make_request(response_format="json_object"))
        assert res.content == "ok"

    def rate_limit_handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(429, headers={"Retry-After": "4"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(rate_limit_handler)) as client:
        provider = OpenRouterProvider(api_key="key", model="or-m", client=client)
        with pytest.raises(LLMRateLimitError) as exc_info:
            await provider.generate(make_request())
        assert exc_info.value.retry_after == "4"


async def test_cloudflare_provider_success_and_auth_error():
    def ok_handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content.decode("utf-8"))
        assert payload["response_format"] == {"type": "json_object"}
        return httpx.Response(
            200,
            json={
                "success": True,
                "choices": [{"message": {"content": '{"status":"ok"}'}}],
                "usage": {"prompt_tokens": 2, "completion_tokens": 2, "total_tokens": 4},
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(ok_handler)) as client:
        provider = CloudflareProvider(
            account_id="acc", api_token="tok", model="cf-m", client=client
        )
        res = await provider.generate(make_request(response_format="json_object"))
        assert res.provider == "cloudflare"

    def auth_handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(401)

    async with httpx.AsyncClient(transport=httpx.MockTransport(auth_handler)) as client:
        provider = CloudflareProvider(
            account_id="acc", api_token="tok", model="cf-m", client=client
        )
        with pytest.raises(LLMAuthenticationError):
            await provider.generate(make_request())


async def test_gemini_provider_json_mode_and_server_error():
    captured = {}

    def ok_handler(request: httpx.Request) -> httpx.Response:
        captured["payload"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": '{"ok":true}'}]}}],
                "usageMetadata": {
                    "promptTokenCount": 4,
                    "candidatesTokenCount": 2,
                    "totalTokenCount": 6,
                },
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(ok_handler)) as client:
        provider = GeminiProvider(api_key="key", model="gem-m", client=client)
        res = await provider.generate(make_request(response_format="json_object"))

    assert captured["payload"]["generationConfig"]["responseMimeType"] == "application/json"
    assert res.provider == "gemini"
    assert res.total_tokens == 6

    def unavailable_handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": "overloaded"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(unavailable_handler)) as client:
        provider = GeminiProvider(api_key="key", model="gem-m", client=client)
        with pytest.raises(LLMTemporaryError):
            await provider.generate(make_request())
