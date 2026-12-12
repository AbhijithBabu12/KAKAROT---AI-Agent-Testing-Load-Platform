import asyncio

from app.llm.health import ProviderHealthMonitor


async def test_initial_state():
    monitor = ProviderHealthMonitor(providers=["groq", "openrouter"])

    status = await monitor.get_status("groq")
    assert status["circuit_state"] == "closed"
    assert status["is_healthy"] is True
    assert status["is_available"] is True
    assert status["failure_count"] == 0
    assert await monitor.get_status("unknown") is None
    assert await monitor.acquire_permission("unknown") is False


async def test_three_failures_open_circuit():
    monitor = ProviderHealthMonitor(
        providers=["groq"],
        failure_threshold=3,
        cooldown_seconds=30,
    )

    for _ in range(3):
        await monitor.record_failure("groq")

    status = await monitor.get_status("groq")
    assert status["circuit_state"] == "open"
    assert status["is_healthy"] is False
    assert status["is_available"] is False
    assert status["failure_count"] == 3


async def test_open_circuit_blocks_requests():
    monitor = ProviderHealthMonitor(
        providers=["groq"],
        failure_threshold=3,
        cooldown_seconds=30,
    )

    for _ in range(3):
        await monitor.record_failure("groq")

    assert await monitor.acquire_permission("groq") is False


async def test_half_open_allows_only_one_probe_and_recovers():
    monitor = ProviderHealthMonitor(
        providers=["groq"],
        failure_threshold=3,
        cooldown_seconds=0.1,
    )

    for _ in range(3):
        await monitor.record_failure("groq")

    await asyncio.sleep(0.15)

    first_permission = await monitor.acquire_permission("groq")
    second_permission = await monitor.acquire_permission("groq")

    assert first_permission is True
    assert second_permission is False

    status = await monitor.get_status("groq")
    assert status["circuit_state"] == "half_open"
    assert status["probe_in_progress"] is True

    await monitor.record_success("groq")

    status = await monitor.get_status("groq")
    assert status["circuit_state"] == "closed"
    assert status["failure_count"] == 0
    assert status["success_count"] == 1
    assert status["probe_in_progress"] is False


async def test_failed_probe_reopens_circuit():
    monitor = ProviderHealthMonitor(
        providers=["groq"],
        failure_threshold=3,
        cooldown_seconds=0.1,
    )

    for _ in range(3):
        await monitor.record_failure("groq")

    await asyncio.sleep(0.15)
    assert await monitor.acquire_permission("groq") is True

    await monitor.record_failure("groq")

    status = await monitor.get_status("groq")
    assert status["circuit_state"] == "open"
    assert status["probe_in_progress"] is False
