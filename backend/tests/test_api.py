import logging

import httpx

from app.core.logging_config import RequestIDFilter, setup_logging
from app.llm.exceptions import LLMRateLimitError
from app.llm.gateway import LLMGateway
from app.llm.retry import RetryManager
from app.main import app
from app.schemas.llm import LLMRequest, LLMResponse


class ApiMockProvider:
    def __init__(self, content: str = "hello", error: Exception | None = None):
        self.content = content
        self.error = error

    async def generate(self, request: LLMRequest) -> LLMResponse:
        if self.error:
            raise self.error
        return LLMResponse(
            provider="groq",
            model="mock-model",
            content=self.content,
            prompt_tokens=3,
            completion_tokens=2,
            total_tokens=5,
        )


def install_gateway(provider: ApiMockProvider) -> LLMGateway:
    gateway = LLMGateway(
        providers={"groq": provider},
        default_provider="groq",
        retry_manager=RetryManager(max_retries=0, initial_delay=0, max_delay=0, jitter=False),
    )
    app.state.llm_gateway = gateway
    return gateway


async def test_health_and_request_id_header():
    app.state.llm_gateway = None
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        root_res = await client.get(
            "/",
            headers={"Origin": "http://localhost:5173"},
        )
        assert root_res.status_code == 200
        assert root_res.headers["X-Request-ID"].startswith("req-")
        assert root_res.headers.get("access-control-allow-origin") == "http://localhost:5173"

        health_res = await client.get("/api/v1/health")
        assert health_res.status_code == 200
        assert health_res.json()["status"] == "healthy"

        compatibility_health_res = await client.get("/health")
        assert compatibility_health_res.status_code == 200
        assert compatibility_health_res.json()["status"] == "healthy"


async def test_uninitialized_gateway_returns_503():
    app.state.llm_gateway = None
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        gen_res = await client.post(
            "/api/v1/llm/generate",
            json={"messages": [{"role": "user", "content": "hi"}]},
        )
        assert gen_res.status_code == 503

        prov_res = await client.get("/api/v1/llm/providers/health")
        assert prov_res.status_code == 503


async def test_generate_and_structured_and_observability_endpoints():
    install_gateway(ApiMockProvider(content='{"action": "bid", "amount": 100}'))
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        gen_res = await client.post(
            "/api/v1/llm/generate",
            json={"messages": [{"role": "user", "content": "hi"}]},
        )
        assert gen_res.status_code == 200
        assert gen_res.json()["provider"] == "groq"

        struct_res = await client.post(
            "/api/v1/llm/generate-structured",
            json={
                "messages": [{"role": "user", "content": "return action"}],
                "json_schema": {
                    "type": "object",
                    "properties": {
                        "action": {"type": "string"},
                        "amount": {"type": "integer"},
                    },
                    "required": ["action", "amount"],
                },
            },
        )
        assert struct_res.status_code == 200
        assert struct_res.json()["data"] == {"action": "bid", "amount": 100}

        obs_res = await client.get("/api/v1/llm/providers/observability")
        assert obs_res.status_code == 200
        body = obs_res.json()
        assert body["request_metrics"]["total_requests"] == 2
        assert "groq" in body["health"]
        assert "groq" in body["provider_metrics"]


async def test_rate_limit_maps_to_429():
    install_gateway(ApiMockProvider(error=LLMRateLimitError("limit", status_code=429)))
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        res = await client.post(
            "/api/v1/llm/generate",
            json={"messages": [{"role": "user", "content": "hi"}]},
        )
        assert res.status_code == 429


def test_setup_logging_is_idempotent():
    setup_logging()
    setup_logging()
    root_logger = logging.getLogger()
    for handler in root_logger.handlers:
        id_filters = [f for f in handler.filters if isinstance(f, RequestIDFilter)]
        assert len(id_filters) == 1


async def test_lifespan_initializes_and_closes_gateway():
    async with app.router.lifespan_context(app):
        gateway = getattr(app.state, "llm_gateway", None)
        assert gateway is not None
        assert gateway.retry_manager.jitter is not False
        assert gateway.health_monitor.failure_threshold >= 1
