import pytest
from playwright.async_api import async_playwright

from app.agents.discovery.browser_manager import run_browser_coroutine


@pytest.mark.asyncio
async def test_playwright_driver_runs_through_browser_loop():
    async def read_browser_name():
        async with async_playwright() as playwright:
            return playwright.chromium.name

    assert await run_browser_coroutine(read_browser_name) == "chromium"
