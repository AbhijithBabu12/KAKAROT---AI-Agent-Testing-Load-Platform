from collections import deque
from urllib.parse import urlparse, urldefrag

from playwright.async_api import Page

from app.agents.discovery.browser_manager import BrowserManager
from app.agents.discovery.network_observer import NetworkObserver
from app.agents.safety import is_url_in_allowed_domains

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
        return is_url_in_allowed_domains(
            url,
            self.allowed_domains,
            allow_ws=False,
        )

    @staticmethod
    def _normalize_url(url: str) -> str:

        url, _ = urldefrag(url)

        parsed = urlparse(url)

        return parsed._replace(fragment="").geturl()

    # --------------------------------------------------
    # MAIN DISCOVERY
    # --------------------------------------------------

    async def discover(self, target_url: str, login_credential=None) -> dict:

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

                    # If a test account was provided, attempt one conservative
                    # login when a login form is observed on the first page(s).
                    if login_credential is not None and not getattr(self, "_did_auth_attempt", False):
                        if await self._attempt_discovery_login(page, login_credential):
                            self._did_auth_attempt = True
                            await page.wait_for_timeout(self.page_wait_ms)
                            post_login_data = await self._extract_page_data(page)
                            if str(page.url) not in visited:
                                visited.add(self._normalize_url(page.url))
                                discovered_pages.append(
                                    DiscoveredPage(
                                        url=page.url,
                                        title=await page.title(),
                                        status=200,
                                        **post_login_data,
                                    )
                                )
                            for link in post_login_data["links"]:
                                href = link.get("href")
                                if href:
                                    norm = self._normalize_url(href)
                                    if norm not in visited and self._is_allowed_domain(norm):
                                        queue.append((norm, depth + 1))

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

    async def _attempt_discovery_login(self, page: Page, credential) -> bool:
        """Best-effort sign-in during discovery so authenticated pages are explored."""
        try:
            pwd = page.locator('input[type="password"]').first
            if not (await pwd.count() and await pwd.is_visible()):
                for trigger_sel in (
                    'button:has-text("Sign in")',
                    'button:has-text("Log in")',
                    'button:has-text("Login")',
                    'a:has-text("Sign in")',
                    'a:has-text("Log in")',
                ):
                    trigger = page.locator(trigger_sel).first
                    if await trigger.count() and await trigger.is_visible():
                        await trigger.click(timeout=3000)
                        await page.wait_for_timeout(300)
                        break

            pwd = page.locator('input[type="password"]').first
            if not (await pwd.count() and await pwd.is_visible()):
                return False

            if getattr(credential, "username", None):
                for user_sel in (
                    'input[autocomplete="username"]',
                    'input[type="email"]',
                    'input[name*="user" i]',
                    'input[name*="email" i]',
                    'input[name*="login" i]',
                    'input[type="text"]',
                ):
                    u_loc = page.locator(user_sel).first
                    if await u_loc.count() and await u_loc.is_visible():
                        await u_loc.fill(credential.username)
                        break

            if getattr(credential, "password", None):
                await pwd.fill(credential.password)

            for submit_sel in (
                'button[type="submit"]',
                'input[type="submit"]',
                'button:has-text("Sign in")',
                'button:has-text("Log in")',
                'button:has-text("Login")',
            ):
                s_loc = page.locator(submit_sel).first
                if await s_loc.count() and await s_loc.is_visible():
                    await s_loc.click(timeout=4000)
                    return True
            await pwd.press("Enter")
            return True
        except Exception:
            return False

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

                const mapField = (field) => ({
                    tag: field.tagName.toLowerCase(),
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
                    options: field.tagName.toLowerCase() === "select"
                        ? Array.from(field.options).slice(0, 12).map(o => ({
                            value: o.value,
                            text: o.text.trim()
                        }))
                        : [],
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
                });

                const forms = Array.from(
                    document.querySelectorAll("form")
                ).map(form => ({
                    action: form.action,
                    method: form.method,
                    fields: Array.from(
                        form.querySelectorAll("input, select, textarea")
                    ).map(mapField)
                }));

                // Also capture SPA inputs/selects rendered outside <form> tags.
                const standaloneFields = Array.from(
                    document.querySelectorAll("input, select, textarea")
                ).filter(el => !el.closest("form")).map(mapField);

                if (standaloneFields.length > 0) {
                    forms.push({
                        action: window.location.pathname,
                        method: "SPA",
                        fields: standaloneFields
                    });
                }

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
