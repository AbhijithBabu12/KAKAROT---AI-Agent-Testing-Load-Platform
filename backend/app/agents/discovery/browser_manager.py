import asyncio
import sys
import threading
from collections.abc import Callable, Coroutine
from typing import Any, TypeVar

from playwright.async_api import async_playwright, Browser, BrowserContext


T = TypeVar("T")


async def run_browser_coroutine(
    coroutine_factory: Callable[[], Coroutine[Any, Any, T]],
) -> T:
    """Run Playwright on a subprocess-capable loop on Windows.

    Uvicorn uses ``SelectorEventLoop`` on Windows when started with
    ``--reload``. Playwright must spawn its driver process and therefore needs
    ``ProactorEventLoop``. Keep the browser coroutine and all Playwright
    objects on a dedicated Proactor loop in a worker thread.
    """
    if sys.platform != "win32":
        return await coroutine_factory()

    parent_loop = asyncio.get_running_loop()
    result: asyncio.Future[T] = parent_loop.create_future()
    ready = threading.Event()
    worker: dict[str, Any] = {"cancel_requested": False}

    def finish(value: T | None = None, error: BaseException | None = None) -> None:
        if result.done():
            return
        if error is not None:
            result.set_exception(error)
        else:
            result.set_result(value)  # type: ignore[arg-type]

    def run() -> None:
        loop = asyncio.ProactorEventLoop()
        asyncio.set_event_loop(loop)
        task = loop.create_task(coroutine_factory())
        worker["loop"] = loop
        worker["task"] = task
        ready.set()

        if worker["cancel_requested"]:
            loop.call_soon(task.cancel)

        try:
            value = loop.run_until_complete(task)
        except BaseException as exc:
            parent_loop.call_soon_threadsafe(finish, None, exc)
        else:
            parent_loop.call_soon_threadsafe(finish, value, None)
        finally:
            try:
                loop.run_until_complete(loop.shutdown_asyncgens())
            finally:
                loop.close()
                asyncio.set_event_loop(None)

    thread = threading.Thread(
        target=run,
        name="kakarot-playwright",
        daemon=True,
    )
    thread.start()

    try:
        return await result
    except asyncio.CancelledError:
        worker["cancel_requested"] = True
        if ready.is_set():
            worker["loop"].call_soon_threadsafe(worker["task"].cancel)
        raise


class BrowserManager:

    def __init__(self, headless: bool = True):
        self.headless = headless
        self.playwright = None
        self.browser: Browser | None = None
        self.context: BrowserContext | None = None

    async def start(self):
        self.playwright = await async_playwright().start()

        self.browser = await self.playwright.chromium.launch(
            headless=self.headless
        )

        self.context = await self.browser.new_context(
            ignore_https_errors=False,
            accept_downloads=False,
            service_workers="block",
        )

        return self

    async def new_page(self):
        if self.context is None:
            raise RuntimeError("BrowserManager has not been started")

        return await self.context.new_page()

    async def close(self):
        if self.context:
            await self.context.close()

        if self.browser:
            await self.browser.close()

        if self.playwright:
            await self.playwright.stop()

        self.context = None
        self.browser = None
        self.playwright = None

    async def __aenter__(self):
        return await self.start()

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        await self.close()
