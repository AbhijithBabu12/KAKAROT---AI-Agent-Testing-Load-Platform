import asyncio
from dataclasses import dataclass


@dataclass
class RequestMetrics:
    total_requests: int = 0
    successful_requests: int = 0
    failed_requests: int = 0

    total_provider_attempts: int = 0
    failed_provider_attempts: int = 0
    successful_provider_attempts: int = 0

    total_fallbacks: int = 0

    total_latency_ms: float = 0.0


class RequestMetricsCollector:

    def __init__(self):
        self.metrics = RequestMetrics()
        self.lock = asyncio.Lock()

    async def record_request(
        self,
        success: bool,
        provider_attempts: int,
        failed_attempts: int,
        latency_ms: float,
        fallback_used: bool = False,
    ):

        async with self.lock:

            self.metrics.total_requests += 1

            if success:
                self.metrics.successful_requests += 1
            else:
                self.metrics.failed_requests += 1

            self.metrics.total_provider_attempts += provider_attempts

            self.metrics.failed_provider_attempts += failed_attempts

            self.metrics.successful_provider_attempts += (
                provider_attempts - failed_attempts
            )

            if fallback_used:
                self.metrics.total_fallbacks += 1

            self.metrics.total_latency_ms += latency_ms

    async def get_metrics(self):

        async with self.lock:

            total = self.metrics.total_requests

            average_latency = (
                self.metrics.total_latency_ms / total
                if total > 0
                else 0
            )

            return {
                "total_requests": self.metrics.total_requests,
                "successful_requests": self.metrics.successful_requests,
                "failed_requests": self.metrics.failed_requests,

                "total_provider_attempts": self.metrics.total_provider_attempts,
                "failed_provider_attempts": self.metrics.failed_provider_attempts,
                "successful_provider_attempts": self.metrics.successful_provider_attempts,

                "total_fallbacks": self.metrics.total_fallbacks,

                "total_latency_ms": round(
                    self.metrics.total_latency_ms, 2
                ),

                "average_latency_ms": round(
                    average_latency, 2
                ),
            }