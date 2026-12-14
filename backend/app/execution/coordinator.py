import asyncio
from collections import defaultdict
import math
import time

from app.agents.schemas.application import ApplicationMap
from app.agents.schemas.execution import (
    EndpointExecutionMetrics,
    ExecutionRequestRecord,
    ExecutionSummary,
)
from app.agents.schemas.planning import WorkloadModel
from app.agents.schemas.scenarios import Scenario
from app.agents.schemas.target import Target
from app.execution.browser_worker import BrowserExecutionWorker
from app.execution.credentials import CredentialResolver
from app.execution.http_worker import HttpLoadWorker
from app.execution.websocket_worker import WebSocketWorker


def _percentile(sorted_values: list[float], pct: float) -> float:
    if not sorted_values:
        return 0.0
    if len(sorted_values) == 1:
        return round(sorted_values[0], 2)
    rank = (pct / 100.0) * (len(sorted_values) - 1)
    low = math.floor(rank)
    high = math.ceil(rank)
    if low == high:
        return round(sorted_values[low], 2)
    weight = rank - low
    interpolated = sorted_values[low] * (1 - weight) + sorted_values[high] * weight
    return round(interpolated, 2)


class ExecutionCoordinator:
    """
    Coordinates deterministic Playwright, HTTPX, and WebSocket execution
    engines against an approved campaign plan and aggregates telemetry.
    """

    def __init__(
        self,
        browser_worker: BrowserExecutionWorker | None = None,
        http_worker: HttpLoadWorker | None = None,
        websocket_worker: WebSocketWorker | None = None,
        max_stored_records: int = 500,
    ):
        self.browser_worker = browser_worker or BrowserExecutionWorker()
        self.http_worker = http_worker or HttpLoadWorker()
        self.websocket_worker = websocket_worker or WebSocketWorker()
        self.max_stored_records = max_stored_records

    async def execute(
        self,
        target: Target | dict,
        scenarios: list[Scenario | dict],
        workload: WorkloadModel | dict | None,
        application_map: ApplicationMap | dict | None = None,
        personas: list[dict] | None = None,
    ) -> ExecutionSummary:
        validated_target = (
            target if isinstance(target, Target) else Target.model_validate(target)
        )
        validated_scenarios = [
            s if isinstance(s, Scenario) else Scenario.model_validate(s)
            for s in scenarios
        ]
        validated_workload = (
            workload
            if isinstance(workload, WorkloadModel)
            else (
                WorkloadModel.model_validate(workload)
                if workload is not None
                else WorkloadModel(
                    total_virtual_users=min(1, validated_target.max_virtual_users),
                    target_requests_per_second=float(
                        min(1, validated_target.max_requests_per_second)
                    ),
                    duration_seconds=validated_target.max_duration_seconds,
                )
            )
        )
        validated_map = (
            application_map
            if isinstance(application_map, ApplicationMap)
            else (
                ApplicationMap.model_validate(application_map)
                if application_map is not None
                else None
            )
        )

        credentials = CredentialResolver.resolve(validated_target.credential_refs)
        overall_start = time.perf_counter()

        # 1. Run browser smoke/functional scenarios first to verify UI & harvest cookies.
        browser_records, cookies = await self.browser_worker.execute(
            target=validated_target,
            scenarios=validated_scenarios,
            application_map=validated_map,
            personas=personas or [],
            credentials=credentials,
        )

        # 2. Run HTTP load and WebSocket checks concurrently.
        ws_connections = (
            validated_map.websocket_connections if validated_map else []
        )
        http_task = asyncio.create_task(
            self.http_worker.execute(
                target=validated_target,
                scenarios=validated_scenarios,
                workload=validated_workload,
                credentials=credentials,
                cookies=cookies,
            )
        )
        ws_task = asyncio.create_task(
            self.websocket_worker.execute(
                target=validated_target,
                websocket_connections=ws_connections,
                concurrency=max(1, validated_workload.total_virtual_users),
            )
        )

        http_records, (ws_records, ws_messages) = await asyncio.gather(
            http_task, ws_task
        )

        total_duration = max(0.001, round(time.perf_counter() - overall_start, 3))
        all_records = [*browser_records, *http_records, *ws_records]

        return self._aggregate(
            records=all_records,
            browser_count=len(browser_records),
            http_count=len(http_records),
            ws_count=len(ws_records),
            ws_messages=ws_messages,
            duration_seconds=total_duration,
        )

    def _aggregate(
        self,
        records: list[ExecutionRequestRecord],
        browser_count: int,
        http_count: int,
        ws_count: int,
        ws_messages: int,
        duration_seconds: float,
    ) -> ExecutionSummary:
        total = len(records)
        successful = sum(1 for r in records if r.success)
        failed = total - successful

        latencies = sorted(r.latency_ms for r in records)
        avg_latency = round(sum(latencies) / total, 2) if total else 0.0

        status_counts: dict[str, int] = defaultdict(int)
        by_endpoint: dict[str, list[ExecutionRequestRecord]] = defaultdict(list)
        errors: list[str] = []

        for record in records:
            code_key = str(record.status_code) if record.status_code is not None else "error"
            status_counts[code_key] += 1
            by_endpoint[f"{record.method} {record.url}"].append(record)
            if record.error and len(errors) < 50:
                errors.append(f"[{record.worker_type}] {record.url}: {record.error}")

        endpoint_metrics: dict[str, EndpointExecutionMetrics] = {}
        for key, ep_records in by_endpoint.items():
            ep_latencies = sorted(r.latency_ms for r in ep_records)
            ep_ok = sum(1 for r in ep_records if r.success)
            endpoint_metrics[key] = EndpointExecutionMetrics(
                total_requests=len(ep_records),
                successful_requests=ep_ok,
                failed_requests=len(ep_records) - ep_ok,
                avg_latency_ms=round(sum(ep_latencies) / len(ep_latencies), 2),
                p95_latency_ms=_percentile(ep_latencies, 95),
            )

        return ExecutionSummary(
            total_requests=total,
            successful_requests=successful,
            failed_requests=failed,
            browser_runs=browser_count,
            http_requests=http_count,
            websocket_connections=ws_count,
            websocket_messages=ws_messages,
            duration_seconds=duration_seconds,
            requests_per_second=round(total / duration_seconds, 2) if total else 0.0,
            avg_latency_ms=avg_latency,
            p50_latency_ms=_percentile(latencies, 50),
            p95_latency_ms=_percentile(latencies, 95),
            p99_latency_ms=_percentile(latencies, 99),
            status_code_counts=dict(status_counts),
            endpoint_metrics=endpoint_metrics,
            records=records[: self.max_stored_records],
            errors=errors,
        )
