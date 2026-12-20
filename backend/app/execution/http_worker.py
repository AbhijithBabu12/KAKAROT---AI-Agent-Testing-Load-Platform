import asyncio
import time
from urllib.parse import urljoin

import httpx

from app.agents.safety import is_url_in_allowed_domains
from app.agents.schemas.execution import ExecutionRequestRecord
from app.agents.schemas.planning import PersonaWorkloadAllocation, WorkloadModel
from app.agents.schemas.scenarios import Scenario, ScenarioType
from app.agents.schemas.target import LoadProfile, Target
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


def compute_concurrency_steps(
    max_vus: int,
    load_profile: LoadProfile,
) -> list[int]:
    """Compute ascending concurrency steps for step-ramp capacity probing."""
    bounded = max(1, max_vus)
    if load_profile == LoadProfile.STEADY or bounded <= 1:
        return [bounded]
    candidates = [
        max(1, bounded // 4),
        max(1, bounded // 2),
        max(1, (3 * bounded) // 4),
        bounded,
    ]
    return list(dict.fromkeys(candidates))


class HttpLoadWorker:
    """Executes deterministic concurrent HTTP traffic with optional step-ramp probing."""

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
        tokens_by_persona: dict[str, str] | None = None,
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

        # Preserve deterministic iteration counts when max_iterations_per_user is specified;
        # otherwise use Target.load_profile for step-ramp capacity discovery.
        if self.max_iterations_per_user is not None:
            planned_vus = max(1, sum(a.virtual_users for a in allocations))
            steps = [planned_vus]
        else:
            steps = compute_concurrency_steps(
                target.max_virtual_users,
                target.load_profile,
            )

        stage_duration = max(0.35, duration / len(steps))
        records: list[ExecutionRequestRecord] = []
        records_lock = asyncio.Lock()

        async def run_virtual_user(
            client: httpx.AsyncClient,
            allocation: PersonaWorkloadAllocation,
            stage_vus: int,
            stage_deadline: float,
        ) -> None:
            credential = (credentials or {}).get(allocation.credential_role or "")

            request_headers: dict[str, str] = {}
            bearer = (
                (tokens_by_persona or {}).get(allocation.persona_name)
                or (credential.token if credential else None)
            )
            if bearer:
                request_headers["Authorization"] = f"Bearer {bearer}"

            persona_cookies: dict[str, str] = {}
            if cookies:
                if all(isinstance(value, str) for value in cookies.values()):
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
            think_seconds = min(
                allocation.think_time_ms / 1000.0,
                max(0.05, stage_duration / 4),
            )

            while time.monotonic() < stage_deadline:
                if (
                    self.max_iterations_per_user is not None
                    and iteration >= self.max_iterations_per_user
                ):
                    break

                method, url, scenario = user_requests[iteration % len(user_requests)]
                iteration += 1

                await limiter.acquire()
                if time.monotonic() >= stage_deadline:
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
                            concurrency_level=stage_vus,
                        )
                    )

                remaining = stage_deadline - time.monotonic()
                if remaining <= 0:
                    break
                if (
                    self.max_iterations_per_user is not None
                    and iteration >= self.max_iterations_per_user
                ):
                    break
                await asyncio.sleep(min(think_seconds, remaining))

        def _allocations_for_stage(stage_vus: int) -> list[tuple[PersonaWorkloadAllocation, int]]:
            total_base = max(1, sum(a.virtual_users for a in allocations))
            if self.max_iterations_per_user is not None:
                return [(a, a.virtual_users) for a in allocations]

            # Distribute stage_vus across personas cleanly.
            counts = [
                max(0, round(stage_vus * (a.virtual_users / total_base)))
                for a in allocations
            ]
            while sum(counts) < stage_vus:
                idx = sum(counts) % len(allocations)
                counts[idx] += 1
            while sum(counts) > stage_vus:
                for i in range(len(counts) - 1, -1, -1):
                    if counts[i] > 0 and sum(counts) > stage_vus:
                        counts[i] -= 1
            if sum(counts) == 0:
                counts[0] = 1
            return [
                (alloc, cnt)
                for alloc, cnt in zip(allocations, counts)
                if cnt > 0
            ]

        async def run_all(client: httpx.AsyncClient) -> None:
            for stage_vus in steps:
                stage_deadline = time.monotonic() + stage_duration
                stage_allocs = _allocations_for_stage(stage_vus)
                tasks = [
                    asyncio.create_task(
                        run_virtual_user(client, allocation, stage_vus, stage_deadline)
                    )
                    for allocation, count in stage_allocs
                    for _ in range(count)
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
