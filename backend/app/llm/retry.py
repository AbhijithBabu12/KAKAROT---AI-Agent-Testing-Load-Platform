import asyncio
import logging
import random
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

logger = logging.getLogger(__name__)


class RetryManager:
    """Manages retry backoff delays, optional jitter, and Retry-After parsing."""

    def __init__(
        self,
        max_retries: int = 2,
        initial_delay: float = 1.0,
        max_delay: float = 5.0,
        jitter: bool | float = True,
    ):
        self.max_retries = max(0, max_retries)
        self.initial_delay = max(0.0, initial_delay)
        self.max_delay = max(0.0, max_delay)
        self.jitter = jitter

    def _apply_jitter(self, delay: float) -> float:
        if delay <= 0:
            return 0.0

        # Check bool before int/float because bool subclasses int in Python.
        if isinstance(self.jitter, bool):
            if not self.jitter:
                return delay
            return delay * (0.5 + 0.5 * random.random())

        ratio = max(0.0, min(1.0, float(self.jitter)))
        if ratio == 0.0:
            return delay
        jittered = delay * random.uniform(1.0 - ratio, 1.0 + ratio)
        return min(max(0.0, jittered), self.max_delay)

    def calculate_delay(
        self,
        attempt: int,
        retry_after: str | None = None,
    ) -> float:
        """Return wait time in seconds for the given 1-based retry attempt."""
        # Respect Retry-After if provided.
        if retry_after:
            try:
                return min(
                    max(0.0, float(retry_after)),
                    self.max_delay,
                )
            except ValueError:
                try:
                    retry_date = parsedate_to_datetime(retry_after)
                    if retry_date.tzinfo is None:
                        retry_date = retry_date.replace(tzinfo=timezone.utc)
                    delay = (
                        retry_date - datetime.now(timezone.utc)
                    ).total_seconds()
                    return min(
                        max(0.0, delay),
                        self.max_delay,
                    )
                except (TypeError, ValueError, OverflowError):
                    pass

        # Exponential backoff with optional jitter.
        exponent = max(0, attempt - 1)
        delay = min(self.initial_delay * (2**exponent), self.max_delay)
        return self._apply_jitter(delay)

    async def wait(
        self,
        attempt: int,
        retry_after: str | None = None,
    ) -> float:
        """Sleep for the computed retry delay and return the duration waited."""
        delay = self.calculate_delay(
            attempt,
            retry_after,
        )

        logger.warning(
            "Waiting %.2fs before retry %s",
            delay,
            attempt,
        )

        await asyncio.sleep(delay)
        return delay
