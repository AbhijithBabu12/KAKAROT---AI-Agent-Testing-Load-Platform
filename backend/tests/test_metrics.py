from app.llm.metrics import LLMMetricsCollector
from app.llm.request_metrics import RequestMetricsCollector


async def test_provider_metrics_collector():
    collector = LLMMetricsCollector(providers=["groq", "openrouter"])

    await collector.record_request(
        provider="groq",
        latency_ms=500,
        success=False,
        retry_count=0,
    )
    await collector.record_request(
        provider="groq",
        latency_ms=700,
        success=False,
        retry_count=1,
    )
    await collector.record_request(
        provider="openrouter",
        latency_ms=1200,
        success=True,
        prompt_tokens=100,
        completion_tokens=50,
        retry_count=0,
        fallback=True,
    )
    await collector.record_request(
        provider="unknown",
        latency_ms=100,
        success=True,
    )

    results = await collector.get_all_metrics()
    groq = results["groq"]
    openrouter = results["openrouter"]

    assert groq["total_requests"] == 2
    assert groq["failed_requests"] == 2
    assert groq["successful_requests"] == 0
    assert groq["average_latency_ms"] == 600.0
    assert groq["retry_count"] == 1

    assert openrouter["total_requests"] == 1
    assert openrouter["successful_requests"] == 1
    assert openrouter["total_tokens"] == 150
    assert openrouter["fallback_count"] == 1
    assert await collector.get_provider_metrics("unknown") is None


async def test_request_metrics_collector():
    collector = RequestMetricsCollector()

    await collector.record_request(
        success=True,
        provider_attempts=3,
        failed_attempts=2,
        latency_ms=4500,
        fallback_used=True,
    )
    await collector.record_request(
        success=True,
        provider_attempts=1,
        failed_attempts=0,
        latency_ms=1200,
        fallback_used=False,
    )
    await collector.record_request(
        success=False,
        provider_attempts=3,
        failed_attempts=3,
        latency_ms=8000,
        fallback_used=False,
    )

    metrics = await collector.get_metrics()

    assert metrics["total_requests"] == 3
    assert metrics["successful_requests"] == 2
    assert metrics["failed_requests"] == 1
    assert metrics["total_provider_attempts"] == 7
    assert metrics["failed_provider_attempts"] == 5
    assert metrics["successful_provider_attempts"] == 2
    assert metrics["total_fallbacks"] == 1
    assert metrics["total_latency_ms"] == 13700.0
