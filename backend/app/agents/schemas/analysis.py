from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field


class ValidationCheck(BaseModel):
    """Single deterministic validation assertion over execution telemetry."""

    check_name: str
    category: Literal[
        "coverage",
        "reliability",
        "functional",
        "negative",
        "latency",
        "websocket",
    ]
    passed: bool
    severity: Literal["info", "warning", "critical"] = "critical"
    details: str
    observed_value: str | None = None
    expected_value: str | None = None


class ValidationSummary(BaseModel):
    """Aggregated deterministic validation results."""

    overall_passed: bool
    total_checks: int = 0
    passed_checks: int = 0
    failed_checks: int = 0
    checks: list[ValidationCheck] = Field(default_factory=list)
    failed_scenarios: list[str] = Field(default_factory=list)
    slow_endpoints: list[str] = Field(default_factory=list)
    server_error_count: int = 0
    error_rate: float = 0.0


class LLMAnalysisNarrative(BaseModel):
    """Structured narrative returned by the LLM Analysis Agent."""

    executive_summary: str
    overall_verdict: Literal["pass", "degraded", "fail"]
    key_findings: list[str] = Field(default_factory=list)
    bottlenecks: list[str] = Field(default_factory=list)
    root_causes: list[str] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)


class CampaignReport(BaseModel):
    """Final testing & load report combining exact telemetry with AI analysis."""

    campaign_id: str
    campaign_name: str
    application_name: str
    overall_verdict: Literal["pass", "degraded", "fail"]
    executive_summary: str
    key_findings: list[str] = Field(default_factory=list)
    bottlenecks: list[str] = Field(default_factory=list)
    root_causes: list[str] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
    metrics_snapshot: dict[str, Any] = Field(default_factory=dict)
    validation_summary: ValidationSummary
    generated_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
