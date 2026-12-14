from collections import defaultdict

from app.agents.schemas.analysis import ValidationCheck, ValidationSummary
from app.agents.schemas.application import ApplicationMap
from app.agents.schemas.execution import ExecutionSummary
from app.agents.schemas.scenarios import Scenario, ScenarioType


class DeterministicValidator:
    """
    Applies deterministic reliability, functional, negative-case, latency SLO,
    and WebSocket assertions to ExecutionSummary telemetry.
    """

    def __init__(
        self,
        max_error_rate: float = 0.05,
        latency_slo_ms: float = 1000.0,
    ):
        self.max_error_rate = max_error_rate
        self.latency_slo_ms = latency_slo_ms

    def validate(
        self,
        execution_summary: ExecutionSummary | dict,
        scenarios: list[Scenario | dict] | None = None,
        application_map: ApplicationMap | dict | None = None,
    ) -> ValidationSummary:
        summary = (
            execution_summary
            if isinstance(execution_summary, ExecutionSummary)
            else ExecutionSummary.model_validate(execution_summary)
        )
        parsed_scenarios = [
            s if isinstance(s, Scenario) else Scenario.model_validate(s)
            for s in (scenarios or [])
        ]
        scenario_types = {s.name: s.scenario_type for s in parsed_scenarios}

        checks: list[ValidationCheck] = []
        failed_scenarios: list[str] = []

        # 1. Execution coverage
        has_traffic = summary.total_requests > 0
        checks.append(
            ValidationCheck(
                check_name="execution_coverage",
                category="coverage",
                passed=has_traffic,
                severity="critical",
                details=(
                    f"Executed {summary.total_requests} total interactions "
                    f"(browser={summary.browser_runs}, http={summary.http_requests}, "
                    f"ws={summary.websocket_connections})."
                    if has_traffic
                    else "Execution produced zero recorded requests."
                ),
                observed_value=str(summary.total_requests),
                expected_value=">= 1",
            )
        )

        # 2. Server errors (5xx)
        server_error_count = 0
        for code_str, count in summary.status_code_counts.items():
            if code_str.isdigit() and int(code_str) >= 500:
                server_error_count += count

        checks.append(
            ValidationCheck(
                check_name="no_server_5xx_errors",
                category="reliability",
                passed=server_error_count == 0,
                severity="critical",
                details=(
                    "No HTTP 5xx server errors observed."
                    if server_error_count == 0
                    else f"Observed {server_error_count} HTTP 5xx server error response(s)."
                ),
                observed_value=str(server_error_count),
                expected_value="0",
            )
        )

        # 3. Overall error rate
        error_rate = (
            round(summary.failed_requests / summary.total_requests, 4)
            if summary.total_requests > 0
            else 0.0
        )
        error_rate_passed = has_traffic and error_rate <= self.max_error_rate
        checks.append(
            ValidationCheck(
                check_name="overall_error_rate",
                category="reliability",
                passed=error_rate_passed,
                severity="critical" if error_rate > 0.20 or not has_traffic else "warning",
                details=(
                    f"Error rate {error_rate * 100:.2f}% is within {self.max_error_rate * 100:.1f}% threshold."
                    if error_rate_passed
                    else f"Error rate {error_rate * 100:.2f}% exceeded {self.max_error_rate * 100:.1f}% threshold."
                ),
                observed_value=f"{error_rate * 100:.2f}%",
                expected_value=f"<= {self.max_error_rate * 100:.1f}%",
            )
        )

        # 4. Per-scenario functional vs negative/edge-case validation
        by_scenario = defaultdict(list)
        for record in summary.records:
            by_scenario[record.scenario_name].append(record)

        negative_failures: list[str] = []
        functional_failures: list[str] = []

        for scenario_name, recs in by_scenario.items():
            failed_count = sum(1 for r in recs if not r.success)
            if failed_count == 0:
                continue
            s_type = scenario_types.get(scenario_name, ScenarioType.FUNCTIONAL)
            if s_type in (ScenarioType.NEGATIVE, ScenarioType.EDGE_CASE):
                negative_failures.append(scenario_name)
            else:
                functional_failures.append(scenario_name)

        failed_scenarios = list(dict.fromkeys([*functional_failures, *negative_failures]))

        checks.append(
            ValidationCheck(
                check_name="functional_and_load_scenarios",
                category="functional",
                passed=len(functional_failures) == 0,
                severity="critical",
                details=(
                    "All executed functional and load scenarios succeeded."
                    if not functional_failures
                    else f"Failures observed in functional/load scenarios: {functional_failures}"
                ),
                observed_value=str(len(functional_failures)),
                expected_value="0 failed scenarios",
            )
        )

        if any(
            t in (ScenarioType.NEGATIVE, ScenarioType.EDGE_CASE)
            for t in scenario_types.values()
        ) or negative_failures:
            checks.append(
                ValidationCheck(
                    check_name="negative_and_edge_case_handling",
                    category="negative",
                    passed=len(negative_failures) == 0,
                    severity="critical",
                    details=(
                        "All negative and edge-case inputs were handled gracefully without 5xx failures."
                        if not negative_failures
                        else f"Negative/edge-case scenarios caused unexpected failures: {negative_failures}"
                    ),
                    observed_value=str(len(negative_failures)),
                    expected_value="0 unexpected failures",
                )
            )

        # 5. Latency SLO check
        slow_endpoints = [
            endpoint
            for endpoint, metrics in summary.endpoint_metrics.items()
            if metrics.p95_latency_ms > self.latency_slo_ms
        ]
        checks.append(
            ValidationCheck(
                check_name="endpoint_p95_latency_slo",
                category="latency",
                passed=len(slow_endpoints) == 0,
                severity="warning",
                details=(
                    f"All endpoints met p95 latency SLO (<= {self.latency_slo_ms:.0f}ms)."
                    if not slow_endpoints
                    else f"{len(slow_endpoints)} endpoint(s) exceeded p95 latency SLO ({self.latency_slo_ms:.0f}ms): {slow_endpoints}"
                ),
                observed_value=f"{summary.p95_latency_ms:.2f}ms overall p95",
                expected_value=f"<= {self.latency_slo_ms:.0f}ms per endpoint",
            )
        )

        # 6. WebSocket stability check (if WebSockets were tested)
        ws_records = [r for r in summary.records if r.worker_type == "websocket"]
        if ws_records:
            ws_failures = sum(1 for r in ws_records if not r.success)
            checks.append(
                ValidationCheck(
                    check_name="websocket_connection_stability",
                    category="websocket",
                    passed=ws_failures == 0,
                    severity="critical",
                    details=(
                        f"All {len(ws_records)} WebSocket checks succeeded."
                        if ws_failures == 0
                        else f"{ws_failures} of {len(ws_records)} WebSocket connection checks failed."
                    ),
                    observed_value=f"{len(ws_records) - ws_failures}/{len(ws_records)} succeeded",
                    expected_value="100% succeeded",
                )
            )

        passed_checks = sum(1 for c in checks if c.passed)
        failed_checks = len(checks) - passed_checks

        return ValidationSummary(
            overall_passed=failed_checks == 0,
            total_checks=len(checks),
            passed_checks=passed_checks,
            failed_checks=failed_checks,
            checks=checks,
            failed_scenarios=failed_scenarios,
            slow_endpoints=slow_endpoints,
            server_error_count=server_error_count,
            error_rate=error_rate,
        )
