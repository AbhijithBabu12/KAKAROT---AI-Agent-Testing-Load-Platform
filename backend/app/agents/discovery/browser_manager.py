from playwright.async_api import async_playwright, Browser, BrowserContext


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