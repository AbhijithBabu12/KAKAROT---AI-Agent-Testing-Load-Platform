from collections.abc import Callable
import re
import time
from urllib.parse import urljoin, urlsplit

from app.agents.discovery.browser_manager import (
    BrowserManager,
    run_browser_coroutine,
)
from app.agents.safety import is_url_in_allowed_domains
from app.agents.schemas.application import ApplicationMap
from app.agents.schemas.execution import ExecutionRequestRecord
from app.agents.schemas.personas import Persona
from app.agents.schemas.scenarios import (
    CredentialField,
    Scenario,
    ScenarioAction,
    ScenarioType,
)
from app.agents.schemas.target import Target
from app.execution.credentials import ResolvedCredential


class BrowserExecutionWorker:
    """Executes functional browser workflows with Playwright within Target scope."""

    def __init__(
        self,
        browser_manager_factory: Callable[[], BrowserManager] | None = None,
        navigation_timeout_ms: int = 15000,
        action_timeout_ms: int = 5000,
        max_scenarios: int = 5,
    ):
        self.browser_manager_factory = (
            browser_manager_factory or (lambda: BrowserManager(headless=True))
        )
        self.navigation_timeout_ms = navigation_timeout_ms
        self.action_timeout_ms = action_timeout_ms
        self.max_scenarios = max_scenarios
        self.last_tokens_by_persona: dict[str, str] = {}

    async def execute(
        self,
        target: Target,
        scenarios: list[Scenario],
        application_map: ApplicationMap | dict | None = None,
        personas: list[Persona | dict] | None = None,
        credentials: dict[str, ResolvedCredential] | None = None,
    ) -> tuple[list[ExecutionRequestRecord], dict[str, dict[str, str]]]:
        return await run_browser_coroutine(
            lambda: self._execute_with_browser(
                target,
                scenarios,
                application_map,
                personas or [],
                credentials or {},
            )
        )

    async def _execute_with_browser(
        self,
        target: Target,
        scenarios: list[Scenario],
        application_map: ApplicationMap | dict | None,
        personas: list[Persona | dict],
        credentials: dict[str, ResolvedCredential],
    ) -> tuple[list[ExecutionRequestRecord], dict[str, dict[str, str]]]:
        """Run browser-facing scenarios and return records plus extracted cookies."""
        base_url = str(target.target_url)
        app_map = (
            application_map
            if isinstance(application_map, ApplicationMap)
            else ApplicationMap.model_validate(application_map)
            if application_map is not None
            else None
        )
        parsed_personas = [
            persona if isinstance(persona, Persona) else Persona.model_validate(persona)
            for persona in personas
        ]
        persona_by_name = {persona.name: persona for persona in parsed_personas}
        browser_scenarios = [
            s
            for s in scenarios
            if s.scenario_type == ScenarioType.FUNCTIONAL
            and (s.target_pages or s.steps)
        ][: self.max_scenarios]

        records: list[ExecutionRequestRecord] = []
        cookies_by_persona: dict[str, dict[str, str]] = {}
        self.last_tokens_by_persona = {}
        if not browser_scenarios and is_url_in_allowed_domains(
            base_url, target.allowed_domains
        ):
            browser_scenarios = [
                Scenario(
                    name="Browser Smoke Navigation",
                    description="Visit the authorized base URL.",
                    scenario_type=ScenarioType.FUNCTIONAL,
                    target_pages=[base_url],
                    expected_outcome="Page responds successfully.",
                )
            ]

        try:
            async with self.browser_manager_factory() as manager:
                contexts = {}
                pages_by_persona = {}
                login_done: set[str] = set()

                async def context_for(persona_name: str):
                    if persona_name in contexts:
                        return contexts[persona_name]

                    persona = persona_by_name.get(persona_name)
                    credential_role = persona.credential_role if persona else None
                    credential = credentials.get(credential_role or "")

                    headers = {}
                    if credential and credential.token:
                        headers["Authorization"] = f"Bearer {credential.token}"

                    browser = getattr(manager, "browser", None)
                    if browser is not None:
                        context = await browser.new_context(
                            ignore_https_errors=False,
                            accept_downloads=False,
                            service_workers="block",
                            extra_http_headers=headers or None,
                        )

                        async def enforce_scope(route):
                            if is_url_in_allowed_domains(
                                route.request.url,
                                target.allowed_domains,
                                allow_ws=True,
                            ):
                                await route.continue_()
                            else:
                                await route.abort()

                        await context.route("**/*", enforce_scope)
                    else:
                        # Preserve compatibility with injected browser fakes.
                        context = getattr(manager, "context", None)
                    contexts[persona_name] = context
                    return context

                async def page_for(persona_name: str):
                    if persona_name not in pages_by_persona:
                        context = await context_for(persona_name)
                        if context is not None and hasattr(context, "new_page"):
                            page_obj = await context.new_page()
                        else:
                            page_obj = await manager.new_page()
                        if hasattr(page_obj, "set_default_timeout"):
                            page_obj.set_default_timeout(self.action_timeout_ms)
                        pages_by_persona[persona_name] = page_obj
                    return pages_by_persona[persona_name]

                async def record_step(
                    scenario: Scenario,
                    persona_name: str,
                    method: str,
                    started: float,
                    success: bool,
                    error: str | None = None,
                    status_code: int | None = None,
                    url: str | None = None,
                ):
                    records.append(
                        ExecutionRequestRecord(
                            scenario_name=scenario.name,
                            persona_name=persona_name,
                            worker_type="browser",
                            method=method,
                            url=url or base_url,
                            status_code=status_code,
                            latency_ms=round((time.perf_counter() - started) * 1000, 2),
                            success=success,
                            error=error,
                        )
                    )

                login_info = app_map.authentication if app_map else None
                login_url = str(login_info.login_url) if login_info and login_info.login_url else None
                explicit_login_personas = {
                    scenario.required_persona or "Default User"
                    for scenario in browser_scenarios
                    if any(step.credential_field is not None for step in scenario.steps)
                }

                for scenario in browser_scenarios:
                    persona_name = scenario.required_persona or "Default User"
                    persona = persona_by_name.get(persona_name)
                    credential = credentials.get(
                        persona.credential_role or "" if persona else ""
                    )
                    context = await context_for(persona_name)
                    page = await page_for(persona_name)
                    has_explicit_login_steps = persona_name in explicit_login_personas

                    if persona and persona.authentication_required and credential is None:
                        started = time.perf_counter()
                        await record_step(
                            scenario,
                            persona_name,
                            "LOGIN",
                            started,
                            False,
                            error=(
                                "No credential resolved for this persona. Add a "
                                "credential reference and configure its environment value."
                            ),
                            url=login_url or base_url,
                        )
                        continue

                    if (
                        persona
                        and persona.authentication_required
                        and credential
                        and (credential.username or credential.password)
                        and not login_url
                        and not has_explicit_login_steps
                    ):
                        started = time.perf_counter()
                        await record_step(
                            scenario,
                            persona_name,
                            "LOGIN",
                            started,
                            False,
                            error=(
                                "Discovery did not find a login page. Provide explicit "
                                "observed login steps or make the login page discoverable."
                            ),
                            url=base_url,
                        )
                        continue

                    # If the planner did not emit explicit credential steps,
                    # perform a conservative login using the observed form.
                    if (
                        not has_explicit_login_steps
                        and persona_name not in login_done
                        and credential
                        and (credential.username or credential.password)
                        and login_url
                    ):
                        login_started = time.perf_counter()
                        try:
                            login_response = await page.goto(
                                login_url,
                                wait_until="domcontentloaded",
                                timeout=self.navigation_timeout_ms,
                            )
                            login_page = next(
                                (
                                    page_info
                                    for page_info in (app_map.pages if app_map else [])
                                    if str(page_info.url).rstrip("/") == login_url.rstrip("/")
                                ),
                                None,
                            )
                            observed_selectors = self._observed_login_selectors(login_page)
                            await self._auto_login(
                                page,
                                credential,
                                observed_selectors,
                                login_url,
                            )
                            await record_step(
                                scenario,
                                persona_name,
                                "LOGIN",
                                login_started,
                                True,
                                status_code=login_response.status if login_response else None,
                                url=login_url,
                            )
                            login_done.add(persona_name)
                        except Exception as exc:
                            await record_step(
                                scenario,
                                persona_name,
                                "LOGIN",
                                login_started,
                                False,
                                error=f"{type(exc).__name__}: {exc}",
                                url=login_url,
                            )
                            continue

                    scenario_failed = False
                    for page_ref in scenario.target_pages:
                        url = self._resolve_url(page_ref, base_url)
                        if not is_url_in_allowed_domains(url, target.allowed_domains):
                            await record_step(
                                scenario, persona_name, "NAVIGATE", time.perf_counter(),
                                False, error="URL is outside the authorized target scope.", url=url,
                            )
                            scenario_failed = True
                            break
                        if login_done and login_url and url.rstrip("/") == login_url.rstrip("/"):
                            continue
                        started = time.perf_counter()
                        try:
                            response = await page.goto(
                                url,
                                wait_until="domcontentloaded",
                                timeout=self.navigation_timeout_ms,
                            )
                            status_code = response.status if response else None
                            success = status_code is None or 200 <= status_code < 400
                            await record_step(
                                scenario, persona_name, "NAVIGATE", started,
                                success, status_code=status_code, url=url,
                                error=None if success else f"Navigation returned HTTP {status_code}.",
                            )
                            if not success:
                                scenario_failed = True
                                break
                        except Exception as exc:
                            await record_step(
                                scenario, persona_name, "NAVIGATE", started,
                                False, error=f"{type(exc).__name__}: {exc}", url=url,
                            )
                            scenario_failed = True
                            break

                    if scenario_failed:
                        continue

                    for step in scenario.steps:
                        if step.operation == ScenarioAction.NAVIGATE and not step.value:
                            continue
                        started = time.perf_counter()
                        method = (
                            "NAVIGATE"
                            if step.operation == ScenarioAction.NAVIGATE
                            else f"UI_{step.operation.value.upper()}"
                        )
                        try:
                            await self._execute_step(page, step, credential, base_url, target)
                            await record_step(
                                scenario, persona_name, method, started, True,
                                url=page.url,
                            )
                        except Exception as exc:
                            await record_step(
                                scenario, persona_name, method, started, False,
                                error=f"{type(exc).__name__}: {exc}", url=page.url,
                            )
                            scenario_failed = True
                            break

                    if not scenario_failed and any(
                        step.credential_field is not None for step in scenario.steps
                    ):
                        login_done.add(persona_name)

                # Extract any JWT/bearer tokens from localStorage/sessionStorage.
                for persona_name, page_obj in pages_by_persona.items():
                    token = await self._extract_storage_token(page_obj)
                    if token:
                        self.last_tokens_by_persona[persona_name] = token

                # Return one isolated session cookie set per persona for HTTP workers.
                for persona_name, context in contexts.items():
                    if context is None or not hasattr(context, "cookies"):
                        continue
                    raw_cookies = await context.cookies()
                    cookies_by_persona[persona_name] = {
                        cookie["name"]: str(cookie["value"])
                        for cookie in raw_cookies
                        if cookie.get("name") and cookie.get("value") is not None
                    }

                for page in pages_by_persona.values():
                    if hasattr(page, "close"):
                        await page.close()
                for persona_name, context in contexts.items():
                    if context is not getattr(manager, "context", None) and context is not None:
                        await context.close()

        except Exception as exc:
            records.append(
                ExecutionRequestRecord(
                    scenario_name="Browser Setup",
                    persona_name=None,
                    worker_type="browser",
                    method="INIT",
                    url=base_url,
                    status_code=None,
                    latency_ms=0.0,
                    success=False,
                    error=f"{type(exc).__name__}: {exc}",
                )
            )

        return records, cookies_by_persona

    @staticmethod
    def _resolve_url(raw: str, base_url: str) -> str:
        return raw if raw.startswith(("http://", "https://")) else urljoin(base_url, raw)

    @staticmethod
    def _observed_login_selectors(page_info) -> dict[str, list[str]]:
        selectors: dict[str, list[str]] = {
            "username": [],
            "password": [],
            "submit": [],
        }
        if page_info is None:
            return selectors

        for element in page_info.elements:
            match = re.search(r"(?:^|, )selector=(.+)$", element)
            if not match:
                continue
            selector = match.group(1).strip()
            lowered = element.lower()
            if element.startswith("Form field:"):
                if "type=password" in lowered or "password" in lowered:
                    selectors["password"].append(selector)
                elif re.search(r"\b(email|user(?:name)?|login)\b", lowered):
                    selectors["username"].append(selector)
            elif element.startswith("Button:") and (
                any(word in lowered for word in ("sign in", "log in", "login", "submit"))
                or "submit" in selector.lower()
            ):
                selectors["submit"].append(selector)

        return selectors

    async def _auto_login(
        self,
        page,
        credential: ResolvedCredential,
        observed_selectors: dict[str, list[str]],
        login_url: str,
    ) -> None:
        """Fill an observed, conventional username/password form without guessing values."""
        # If password field is hidden inside a modal/drawer, click a Sign In trigger first.
        pwd_probe = page.locator('input[type="password"]').first
        if not (await pwd_probe.count() and await pwd_probe.is_visible()):
            for trigger in (
                'button:has-text("Sign in")',
                'button:has-text("Log in")',
                'button:has-text("Login")',
                'a:has-text("Sign in")',
                'a:has-text("Log in")',
            ):
                trig_loc = page.locator(trigger).first
                if await trig_loc.count() and await trig_loc.is_visible():
                    await trig_loc.click()
                    if hasattr(page, "wait_for_timeout"):
                        await page.wait_for_timeout(300)
                    break

        if credential.username:
            await self._fill_first(
                page,
                [
                    *observed_selectors["username"],
                    'input[autocomplete="username"]',
                    'input[type="email"]',
                    'input[name*="username" i]',
                    'input[name*="user" i]',
                    'input[name*="login" i]',
                    'input[name*="email" i]',
                ],
                credential.username,
                "username",
            )
        if credential.password:
            await self._fill_first(
                page,
                [
                    *observed_selectors["password"],
                    'input[autocomplete="current-password"]',
                    'input[type="password"]',
                    'input[name*="password" i]',
                ],
                credential.password,
                "password",
            )

        for selector in (
            *observed_selectors["submit"],
            'button[type="submit"]',
            'input[type="submit"]',
            'button:has-text("Sign in")',
            'button:has-text("Log in")',
            'button:has-text("Login")',
        ):
            locator = page.locator(selector).first
            if await locator.count() and await locator.is_visible():
                await locator.click()
                await self._confirm_auto_login(page, login_url)
                return

        form = page.locator("form").first
        if await form.count():
            await form.press("Enter")
            await self._confirm_auto_login(page, login_url)
            return
        raise ValueError("No visible login submit control was found.")

    @staticmethod
    async def _confirm_auto_login(page, login_url: str) -> None:
        current_url = str(getattr(page, "url", ""))
        current = urlsplit(current_url)
        login = urlsplit(login_url)
        current_route = (current.scheme, current.netloc, current.path.rstrip("/"))
        login_route = (login.scheme, login.netloc, login.path.rstrip("/"))
        if current_route != login_route:
            return

        password_input = page.locator('input[type="password"]').first
        if await password_input.count() and await password_input.is_visible():
            raise AssertionError(
                "The login form is still visible after submission; authentication was not confirmed."
            )

    @staticmethod
    async def _fill_first(page, selectors: list[str], value: str, field_name: str):
        for selector in selectors:
            locator = page.locator(selector).first
            if await locator.count() and await locator.is_visible():
                await locator.fill(value)
                return
        raise ValueError(f"No visible {field_name} input was found on the login form.")

    @staticmethod
    async def _extract_storage_token(page) -> str | None:
        if not hasattr(page, "evaluate"):
            return None
        try:
            token = await page.evaluate(
                """
                () => {
                    const keys = ['token', 'access_token', 'authToken', 'jwt', 'id_token', 'auth_token'];
                    for (const store of [window.localStorage, window.sessionStorage]) {
                        if (!store) continue;
                        for (const k of keys) {
                            const val = store.getItem(k);
                            if (val && val.length > 10) return val;
                        }
                        for (let i = 0; i < store.length; i++) {
                            const key = store.key(i) || '';
                            if (key.includes('auth-token') || key.includes('access_token')) {
                                const raw = store.getItem(key);
                                if (!raw) continue;
                                try {
                                    const parsed = JSON.parse(raw);
                                    if (parsed?.access_token) return parsed.access_token;
                                } catch {}
                                if (raw.length > 10) return raw;
                            }
                        }
                    }
                    return null;
                }
                """
            )
            return str(token) if token else None
        except Exception:
            return None

    @staticmethod
    async def _select_smart(locator, value: str | None) -> None:
        if value is not None:
            try:
                await locator.select_option(value)
                return
            except Exception:
                try:
                    await locator.select_option(label=value)
                    return
                except Exception:
                    pass
        if hasattr(locator, "evaluate"):
            first_opt = await locator.evaluate(
                """el => {
                    const opts = Array.from(el.options || []);
                    const valid = opts.find(o => !o.disabled && o.value !== '');
                    return valid ? valid.value : (opts[0]?.value ?? null);
                }"""
            )
            if first_opt is not None:
                await locator.select_option(first_opt)
                return
        raise ValueError("Select step is missing a matching option value.")

    async def _execute_step(
        self,
        page,
        step,
        credential: ResolvedCredential | None,
        base_url: str,
        target: Target,
    ) -> None:
        if step.operation == ScenarioAction.NAVIGATE:
            url = self._resolve_url(step.value or "", base_url)
            if not is_url_in_allowed_domains(url, target.allowed_domains):
                raise ValueError("Navigation step is outside the authorized target scope.")
            await page.goto(url, wait_until="domcontentloaded", timeout=self.navigation_timeout_ms)
            return

        if not step.selector:
            raise ValueError(f"{step.operation.value} step is missing a selector.")
        locator = page.locator(step.selector).first
        if hasattr(locator, "scroll_into_view_if_needed"):
            try:
                await locator.scroll_into_view_if_needed(timeout=self.action_timeout_ms)
            except Exception:
                pass

        if step.operation == ScenarioAction.FILL:
            value = step.value
            if step.credential_field == CredentialField.USERNAME and credential:
                value = credential.username
            elif step.credential_field == CredentialField.PASSWORD and credential:
                value = credential.password
            elif step.credential_field == CredentialField.TOKEN and credential:
                value = credential.token

            tag_name = "input"
            if hasattr(locator, "evaluate"):
                try:
                    tag_name = await locator.evaluate("el => el.tagName.toLowerCase()")
                except Exception:
                    tag_name = "input"

            if tag_name == "select":
                await self._select_smart(locator, value)
                return

            if value is None:
                raise ValueError("The required credential or input value is unavailable.")
            await locator.fill(value)
        elif step.operation == ScenarioAction.CLICK:
            if hasattr(locator, "wait_for"):
                await locator.wait_for(state="visible", timeout=self.action_timeout_ms)
            await locator.click()
        elif step.operation == ScenarioAction.SELECT:
            await self._select_smart(locator, step.value)
        elif step.operation == ScenarioAction.ASSERT_VISIBLE:
            if not await locator.is_visible():
                raise AssertionError(f"Expected element to be visible: {step.selector}")
        elif step.operation == ScenarioAction.ASSERT_TEXT:
            expected = step.value or step.expected_result
            actual = await locator.inner_text()
            if expected not in actual:
                raise AssertionError(
                    f"Expected text {expected!r} was not found in {actual!r}."
                )
