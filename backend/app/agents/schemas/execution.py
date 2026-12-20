from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field


class SafetyCheckResult(BaseModel):
    """Structured result from the deterministic pre-execution Safety Gate."""

    approved: bool
    checks: list[str] = Field(default_factory=list)
    violations: list[str] = Field(default_factory=list)
    checked_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )


class ExecutionRequestRecord(BaseModel):
    """Single recorded interaction from a browser, HTTP, or WebSocket worker."""

    scenario_name: str
    persona_name: str | None = None
    worker_type: Literal["browser", "http", "websocket"]
    method: str
    url: str
    status_code: int | None = None
    latency_ms: float = Field(ge=0.0)
    success: bool
    error: str | None = None
    concurrency_level: int | None = None
    timestamp: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )


class EndpointExecutionMetrics(BaseModel):
    """Aggregated performance stats for one endpoint/worker target."""

    total_requests: int = 0
    successful_requests: int = 0
    failed_requests: int = 0
    avg_latency_ms: float = 0.0
    p95_latency_ms: float = 0.0


class ConcurrencyStageMetrics(BaseModel):
    """Performance telemetry observed at a single concurrency step."""

    virtual_users: int
    total_requests: int = 0
    successful_requests: int = 0
    failed_requests: int = 0
    error_rate: float = 0.0
    requests_per_second: float = 0.0
    avg_latency_ms: float = 0.0
    p95_latency_ms: float = 0.0
    passed: bool = True


class CapacityProfile(BaseModel):
    """True capacity & breaking-point summary across stepped concurrency stages."""

    load_profile: Literal["step_ramp", "steady"] = "step_ramp"
    max_tested_users: int = 0
    recommended_max_concurrent_users: int = 0
    breaking_point_users: int | None = None
    capacity_verdict: str = ""
    stages: list[ConcurrencyStageMetrics] = Field(default_factory=list)


class ExecutionSummary(BaseModel):
    """Aggregated telemetry produced by the Execution Coordinator."""

    total_requests: int = 0
    successful_requests: int = 0
    failed_requests: int = 0

    browser_runs: int = 0
    http_requests: int = 0
    websocket_connections: int = 0
    websocket_messages: int = 0

    duration_seconds: float = 0.0
    requests_per_second: float = 0.0

    avg_latency_ms: float = 0.0
    p50_latency_ms: float = 0.0
    p95_latency_ms: float = 0.0
    p99_latency_ms: float = 0.0

    status_code_counts: dict[str, int] = Field(default_factory=dict)
    endpoint_metrics: dict[str, EndpointExecutionMetrics] = Field(
        default_factory=dict
    )
    capacity_profile: CapacityProfile | None = None
    records: list[ExecutionRequestRecord] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
