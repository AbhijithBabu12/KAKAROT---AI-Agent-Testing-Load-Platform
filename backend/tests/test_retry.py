import time
from email.utils import formatdate
from unittest.mock import AsyncMock, patch

from app.llm.retry import RetryManager


def test_exponential_backoff_without_jitter():
    retry = RetryManager(max_retries=3, initial_delay=1.0, max_delay=5.0, jitter=False)

    assert retry.calculate_delay(1) == 1.0
    assert retry.calculate_delay(2) == 2.0
    assert retry.calculate_delay(3) == 4.0
    assert retry.calculate_delay(4) == 5.0


def test_exponential_backoff_with_equal_jitter():
    retry = RetryManager(max_retries=2, initial_delay=2.0, max_delay=5.0, jitter=True)

    for attempt, expected_cap in [(1, 2.0), (2, 4.0), (3, 5.0)]:
        for _ in range(25):
            delay = retry.calculate_delay(attempt)
            assert expected_cap * 0.5 <= delay <= expected_cap


def test_exponential_backoff_with_float_jitter_ratio():
    retry = RetryManager(max_retries=2, initial_delay=2.0, max_delay=5.0, jitter=0.2)

    for attempt, base in [(1, 2.0), (2, 4.0), (3, 5.0)]:
        for _ in range(25):
            delay = retry.calculate_delay(attempt)
            assert base * 0.8 <= delay <= min(base * 1.2, 5.0)


def test_retry_after_numeric_seconds():
    retry = RetryManager(max_retries=2, initial_delay=1.0, max_delay=5.0)

    assert retry.calculate_delay(1, retry_after="3") == 3.0
    assert retry.calculate_delay(1, retry_after="12") == 5.0
    assert retry.calculate_delay(1, retry_after="-2") == 0.0


def test_retry_after_http_date():
    retry = RetryManager(max_retries=2, initial_delay=1.0, max_delay=5.0)

    future_date = formatdate(time.time() + 3.5, usegmt=True)
    delay = retry.calculate_delay(1, retry_after=future_date)
    assert 0.0 < delay <= 5.0

    past_date = formatdate(time.time() - 10, usegmt=True)
    assert retry.calculate_delay(1, retry_after=past_date) == 0.0


def test_invalid_retry_after_falls_back_to_backoff():
    retry = RetryManager(max_retries=2, initial_delay=1.0, max_delay=5.0, jitter=False)
    assert retry.calculate_delay(2, retry_after="not-a-date") == 2.0


async def test_retry_wait_sleeps_computed_delay():
    retry = RetryManager(max_retries=2, initial_delay=1.0, max_delay=5.0, jitter=False)

    with patch("app.llm.retry.asyncio.sleep", new=AsyncMock()) as mock_sleep:
        waited = await retry.wait(attempt=2)

    assert waited == 2.0
    mock_sleep.assert_awaited_once_with(2.0)
