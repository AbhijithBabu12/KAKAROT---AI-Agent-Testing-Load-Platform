import asyncio

from dataclasses import dataclass, field


@dataclass
class ProviderMetrics:

    total_requests: int = 0
    successful_requests: int = 0
    failed_requests: int = 0

    total_latency_ms: float = 0.0

    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0

    retry_count: int = 0
    fallback_count: int = 0


class LLMMetricsCollector:

    def __init__(self, providers: list[str]):

        self.metrics = {
            provider: ProviderMetrics()
            for provider in providers
        }

        self.lock = asyncio.Lock()

    async def record_request(
        self,
        provider: str,
        latency_ms: float,
        success: bool,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        retry_count: int = 0,
        fallback: bool = False,
    ):

        async with self.lock:

            metric = self.metrics.get(provider)

            if metric is None:
                return

            metric.total_requests += 1

            if success:
                metric.successful_requests += 1
            else:
                metric.failed_requests += 1

            metric.total_latency_ms += latency_ms

            metric.prompt_tokens += prompt_tokens
            metric.completion_tokens += completion_tokens

            metric.total_tokens += (
                prompt_tokens + completion_tokens
            )

            metric.retry_count += retry_count

            if fallback:
                metric.fallback_count += 1

    async def get_provider_metrics(self, provider: str):

        async with self.lock:

            metric = self.metrics.get(provider)

            if metric is None:
                return None

            average_latency = (
                metric.total_latency_ms / metric.total_requests
                if metric.total_requests > 0
                else 0
            )

            return {
                "provider": provider,
                "total_requests": metric.total_requests,
                "successful_requests": metric.successful_requests,
                "failed_requests": metric.failed_requests,
                "total_latency_ms": round(
                    metric.total_latency_ms, 2
                ),
                "average_latency_ms": round(
                    average_latency, 2
                ),
                "prompt_tokens": metric.prompt_tokens,
                "completion_tokens": metric.completion_tokens,
                "total_tokens": metric.total_tokens,
                "retry_count": metric.retry_count,
                "fallback_count": metric.fallback_count,
            }

    async def get_all_metrics(self):

        results = {}

        for provider in self.metrics:
            results[provider] = (
                await self.get_provider_metrics(provider)
            )

        return results