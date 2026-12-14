import asyncio
import time
from urllib.parse import urljoin

import httpx

from app.agents.safety import is_url_in_allowed_domains
from app.agents.schemas.execution import ExecutionRequestRecord
from app.agents.schemas.planning import PersonaWorkloadAllocation, WorkloadModel
from app.agents.schemas.scenarios import Scenario, ScenarioType
from app.agents.schemas.target import Target
from app.execution.credentials import ResolvedCredential


class _RateLimiter:
    """Simple async interval pacer enforcing max requests per second."""

    def __init__(self, requests_per_second: float):
        self._interval = (
            1.0 / requests_per_second if requests_per_second > 0 else 0.0
        )
        self._lock = asyncio.Lock()
        self._next_allowed = 0.0

    async def acquire(self) -> None:
        if self._interval <= 0:
            return
        async with self._lock:
            now = time.monotonic()
            if self._next_allowed > now:
                await asyncio.sleep(self._next_allowed - now)
                now = time.monotonic()
            self._next_allowed = max(now, self._next_allowed) + self._interval


class HttpLoadWorker:
    """Executes deterministic concurrent HTTP traffic guided by WorkloadModel."""

    def __init__(
        self,
        http_client: httpx.AsyncClient | None = None,
        request_timeout: float = 10.0,
        max_iterations_per_user: int | None = None,
    ):
        self._external_client = http_client
        self.request_timeout = request_timeout
        self.max_iterations_per_user = max_iterations_per_user

    @staticmethod
    def _parse_endpoint(raw_endpoint: str, base_url: str) -> tuple[str, str]:
        parts = raw_endpoint.strip().split(None, 1)
        if len(parts) == 2 and parts[0].upper() in {
            "GET",
            "POST",
            "PUT",
            "PATCH",
            "DELETE",
            "HEAD",
            "OPTIONS",
        }:
            method, target = parts[0].upper(), parts[1].strip()
        else:
            method, target = "GET", parts[0].strip()

        resolved_url = (
            target
            if target.startswith(("http://", "https://"))
            else urljoin(base_url, target)
        )
        return method, resolved_url

    def _build_scenario_requests(
        self,
        scenarios: list[Scenario],
        target: Target,
    ) -> dict[str, list[tuple[str, str, Scenario]]]:
        base_url = str(target.target_url)
        by_scenario: dict[str, list[tuple[str, str, Scenario]]] = {}

        for scenario in scenarios:
            requests: list[tuple[str, str, Scenario]] = []

            for ep in scenario.target_endpoints:
                method, url = self._parse_endpoint(ep, base_url)
                if is_url_in_allowed_domains(url, target.allowed_domains):
                    requests.append((method, url, scenario))

            for page in scenario.target_pages:
                url = (
                    page
                    if page.startswith(("http://", "https://"))
                    else urljoin(base_url, page)
                )
                if is_url_in_allowed_domains(url, target.allowed_domains):
                    requests.append(("GET", url, scenario))

            if not requests and is_url_in_allowed_domains(base_url, target.allowed_domains):
                requests.append(("GET", base_url, scenario))

            if requests:
                by_scenario[scenario.name] = requests

        return by_scenario

    async def execute(
        self,
        target: Target,
        scenarios: list[Scenario],
        workload: WorkloadModel,
        credentials: dict[str, ResolvedCredential] | None = None,
        cookies: dict[str, dict[str, str]] | dict[str, str] | None = None,
    ) -> list[ExecutionRequestRecord]:
        base_url = str(target.target_url)
        scenario_map = self._build_scenario_requests(scenarios, target)
        default_requests = [
            ("GET", base_url, Scenario(
                name="Target Smoke Check",
                description="Default base URL check",
                scenario_type=ScenarioType.FUNCTIONAL,
                expected_outcome="200 OK",
            ))
        ]

        allocations = workload.persona_allocations
        if not allocations:
            allocations = [
                PersonaWorkloadAllocation(
                    persona_name="Default Worker",
                    virtual_users=min(1, target.max_virtual_users),
                    requests_per_second=min(1.0, float(target.max_requests_per_second)),
                    think_time_ms=200,
                    scenario_names=list(scenario_map.keys()),
                )
            ]

        total_rps = min(
            float(target.max_requests_per_second),
            workload.target_requests_per_second or float(target.max_requests_per_second),
        )
        limiter = _RateLimiter(total_rps)
        duration = min(workload.duration_seconds, target.max_duration_seconds)
        deadline = time.monotonic() + duration

        records: list[ExecutionRequestRecord] = []
        records_lock = asyncio.Lock()

        async def run_virtual_user(
            client: httpx.AsyncClient,
            allocation: PersonaWorkloadAllocation,
        ) -> None:
            credential = (credentials or {}).get(allocation.credential_role or "")

            request_headers: dict[str, str] = {}
            if credential and credential.token:
                request_headers["Authorization"] = f"Bearer {credential.token}"

            persona_cookies: dict[str, str] = {}
            if cookies:
                if all(isinstance(value, str) for value in cookies.values()):
                    # Backward compatibility for callers with one shared session.
                    persona_cookies = cookies  # type: ignore[assignment]
                else:
                    persona_cookies = cookies.get(allocation.persona_name, {})  # type: ignore[arg-type]
            if persona_cookies:
                request_headers["Cookie"] = "; ".join(
                    f"{name}={value}" for name, value in persona_cookies.items()
                )

            user_requests: list[tuple[str, str, Scenario]] = []
            for name in allocation.scenario_names:
                user_requests.extend(scenario_map.get(name, []))
            if not user_requests:
                for reqs in scenario_map.values():
                    user_requests.extend(reqs)
            if not user_requests:
                user_requests = default_requests

            iteration = 0
            think_seconds = min(allocation.think_time_ms / 1000.0, max(0.05, duration / 4))

            while time.monotonic() < deadline:
                if (
                    self.max_iterations_per_user is not None
                    and iteration >= self.max_iterations_per_user
                ):
                    break

                method, url, scenario = user_requests[iteration % len(user_requests)]
                iteration += 1

                await limiter.acquire()
                if time.monotonic() >= deadline:
                    break

                req_start = time.perf_counter()
                status_code: int | None = None
                success = False
                error_msg: str | None = None

                try:
                    response = await client.request(
                        method,
                        url,
                        headers=request_headers or None,
                    )
                    status_code = response.status_code
                    if scenario.scenario_type in (
                        ScenarioType.NEGATIVE,
                        ScenarioType.EDGE_CASE,
                    ):
                        success = 200 <= status_code < 500
                    else:
                        success = 200 <= status_code < 400
                except httpx.HTTPError as exc:
                    error_msg = f"{type(exc).__name__}: {exc}"

                latency_ms = round((time.perf_counter() - req_start) * 1000, 2)

                async with records_lock:
                    records.append(
                        ExecutionRequestRecord(
                            scenario_name=scenario.name,
                            persona_name=allocation.persona_name,
                            worker_type="http",
                            method=method,
                            url=url,
                            status_code=status_code,
                            latency_ms=latency_ms,
                            success=success,
                            error=error_msg,
                        )
                    )

                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                if (
                    self.max_iterations_per_user is not None
                    and iteration >= self.max_iterations_per_user
                ):
                    break
                await asyncio.sleep(min(think_seconds, remaining))

        async def run_all(client: httpx.AsyncClient) -> None:
            tasks = [
                asyncio.create_task(run_virtual_user(client, allocation))
                for allocation in allocations
                for _ in range(allocation.virtual_users)
            ]
            if tasks:
                await asyncio.gather(*tasks)

        if self._external_client is not None:
            await run_all(self._external_client)
        else:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(self.request_timeout),
                follow_redirects=True,
            ) as client:
                await run_all(client)

        return records
