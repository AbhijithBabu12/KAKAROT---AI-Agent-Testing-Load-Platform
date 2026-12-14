from collections import deque
from urllib.parse import urlparse, urldefrag

from playwright.async_api import Page

from app.agents.discovery.browser_manager import BrowserManager
from app.agents.discovery.network_observer import NetworkObserver

from app.agents.schemas.discovery import (
    DiscoveryResult,
    DiscoveredPage,
    DiscoveryStatus,
)


class WebsiteExplorer:

    def __init__(
        self,
        allowed_domains: list[str],
        max_pages: int = 10,
        max_depth: int = 2,
        navigation_timeout: int = 30000,
        page_wait_ms: int = 1000,
    ):

        self.allowed_domains = {
            domain.lower().strip().rstrip(".")
            for domain in allowed_domains
            if domain.strip()
        }

        if not self.allowed_domains:
            raise ValueError("At least one allowed domain is required")

        if max_pages < 1:
            raise ValueError("max_pages must be at least 1")

        if max_depth < 0:
            raise ValueError("max_depth cannot be negative")

        self.max_pages = max_pages
        self.max_depth = max_depth
        self.navigation_timeout = navigation_timeout
        self.page_wait_ms = page_wait_ms

    # --------------------------------------------------
    # DOMAIN VALIDATION
    # --------------------------------------------------

    def _is_allowed_domain(self, url: str) -> bool:

        try:
            parsed = urlparse(url)

            if parsed.scheme not in ("http", "https"):
                return False

            hostname = parsed.hostname

            if not hostname:
                return False

            hostname = hostname.lower().rstrip(".")

            return any(
                hostname == domain
                or hostname.endswith("." + domain)
                for domain in self.allowed_domains
            )

        except (ValueError, TypeError):
            return False

    @staticmethod
    def _normalize_url(url: str) -> str:

        url, _ = urldefrag(url)

        parsed = urlparse(url)

        return parsed._replace(fragment="").geturl()

    # --------------------------------------------------
    # MAIN DISCOVERY
    # --------------------------------------------------

    async def discover(self, target_url: str) -> dict:

        if not self._is_allowed_domain(target_url):
            raise ValueError("Target domain is not permitted")

        target_url = self._normalize_url(target_url)

        visited = set()
        queue = deque([(target_url, 0)])

        discovered_pages = []
        discovery_errors = []

        observer = NetworkObserver()

        async with BrowserManager() as browser:

            # Apply domain restrictions to every page in this context.
            async def enforce_domain_scope(route):

                if self._is_allowed_domain(route.request.url):
                    await route.continue_()
                else:
                    await route.abort()

            await browser.context.route(
                "**/*",
                enforce_domain_scope,
            )

            while queue and len(visited) < self.max_pages:

                current_url, depth = queue.popleft()

                current_url = self._normalize_url(current_url)

                if current_url in visited:
                    continue

                if not self._is_allowed_domain(current_url):
                    continue

                visited.add(current_url)

                page = await browser.new_page()

                observer.attach(page)

                try:

                    response = await page.goto(
                        current_url,
                        wait_until="domcontentloaded",
                        timeout=self.navigation_timeout,
                    )

                    await page.wait_for_timeout(
                        self.page_wait_ms
                    )

                    page_data = await self._extract_page_data(page)

                    discovered_page = DiscoveredPage(
                        url=page.url,
                        title=await page.title(),
                        status=(
                            response.status
                            if response
                            else None
                        ),
                        **page_data,
                    )

                    discovered_pages.append(discovered_page)

                    # Discover links only within the configured depth.
                    if depth < self.max_depth:

                        for link in page_data["links"]:

                            href = link.get("href")

                            if not href:
                                continue

                            normalized = self._normalize_url(href)

                            if normalized in visited:
                                continue

                            if not self._is_allowed_domain(normalized):
                                continue

                            queue.append(
                                (normalized, depth + 1)
                            )

                except Exception as exc:

                    discovery_errors.append(
                        f"Failed to explore {current_url}: "
                        f"{type(exc).__name__}: {exc}"
                    )

                finally:

                    await page.close()

            network_data = observer.get_results()

        # --------------------------------------------------
        # BUILD FINAL DISCOVERY RESULT
        # --------------------------------------------------

        if not discovered_pages:
            status = DiscoveryStatus.FAILED

        elif discovery_errors or queue:
            status = DiscoveryStatus.PARTIAL

        else:
            status = DiscoveryStatus.COMPLETED

        result = DiscoveryResult(
            target_url=target_url,
            visited_pages=discovered_pages,
            pages_visited=len(discovered_pages),
            discovery_errors=discovery_errors,
            discovery_status=status,
            **network_data,
        )

        # Return JSON-compatible data for existing callers.
        return result.model_dump(mode="json")

    # --------------------------------------------------
    # PAGE EXTRACTION
    # --------------------------------------------------

    async def _extract_page_data(self, page: Page):

        return await page.evaluate("""
            () => {

                const links = Array.from(
                    document.querySelectorAll("a[href]")
                ).map(a => ({
                    text: a.innerText.trim(),
                    href: a.href,
                    id: a.id,
                    selector: a.id
                        ? `#${CSS.escape(a.id)}`
                        : a.getAttribute("data-testid")
                            ? `[data-testid="${CSS.escape(a.getAttribute("data-testid"))}"]`
                            : ""
                }));

                const buttons = Array.from(
                    document.querySelectorAll("button")
                ).map(button => ({
                    text: button.innerText.trim(),
                    type: button.type,
                    id: button.id,
                    test_id: button.getAttribute("data-testid") || "",
                    aria_label: button.getAttribute("aria-label") || "",
                    selector: button.id
                        ? `#${CSS.escape(button.id)}`
                        : button.getAttribute("data-testid")
                            ? `[data-testid="${CSS.escape(button.getAttribute("data-testid"))}"]`
                            : button.type === "submit"
                                ? 'button[type="submit"]'
                                : ""
                }));

                const forms = Array.from(
                    document.querySelectorAll("form")
                ).map(form => ({
                    action: form.action,
                    method: form.method,

                    fields: Array.from(
                        form.querySelectorAll(
                            "input, select, textarea"
                        )
                    ).map(field => ({
                        name: field.name,
                        type: field.type,
                        id: field.id,
                        test_id: field.getAttribute("data-testid") || "",
                        placeholder: field.getAttribute("placeholder") || "",
                        aria_label: field.getAttribute("aria-label") || "",
                        label: field.labels
                            ? Array.from(field.labels).map(label => label.innerText.trim()).join(" ")
                            : "",
                        required: field.required,
                        selector: field.id
                            ? `#${CSS.escape(field.id)}`
                            : field.getAttribute("data-testid")
                                ? `[data-testid="${CSS.escape(field.getAttribute("data-testid"))}"]`
                                : field.name
                                    ? `${field.tagName.toLowerCase()}[name="${CSS.escape(field.name)}"]`
                                    : field.getAttribute("aria-label")
                                        ? `${field.tagName.toLowerCase()}[aria-label="${CSS.escape(field.getAttribute("aria-label"))}"]`
                                        : field.getAttribute("placeholder")
                                            ? `${field.tagName.toLowerCase()}[placeholder="${CSS.escape(field.getAttribute("placeholder"))}"]`
                                            : ""
                    }))
                }));

                const headings = Array.from(
                    document.querySelectorAll("h1, h2, h3")
                ).map(heading => ({
                    tag: heading.tagName,
                    text: heading.innerText.trim()
                }));

                return {
                    links,
                    buttons,
                    forms,
                    headings
                };
            }
        """)
