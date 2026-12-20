import json
import logging
from typing import Literal

from app.agents.schemas.analysis import (
    CampaignReport,
    LLMAnalysisNarrative,
    ValidationSummary,
)
from app.agents.schemas.execution import ExecutionSummary
from app.analysis.prompts import ANALYSIS_REPORT_SYSTEM_PROMPT
from app.schemas.llm import LLMMessage, LLMRequest

logger = logging.getLogger(__name__)


class ReportGenerator:
    """
    Combines deterministic ExecutionSummary and ValidationSummary with LLM
    root-cause analysis to generate a grounded CampaignReport.
    """

    def __init__(self, gateway):
        self.gateway = gateway

    @staticmethod
    def _enforce_verdict(
        proposed: Literal["pass", "degraded", "fail"],
        validation: ValidationSummary,
    ) -> Literal["pass", "degraded", "fail"]:
        has_critical_failure = any(
            not check.passed and check.severity == "critical"
            for check in validation.checks
        )
        if has_critical_failure or validation.server_error_count > 0:
            return "fail"
        if not validation.overall_passed and proposed == "pass":
            return "degraded"
        return proposed

    @staticmethod
    def _build_metrics_snapshot(summary: ExecutionSummary) -> dict:
        return {
            "total_requests": summary.total_requests,
            "successful_requests": summary.successful_requests,
            "failed_requests": summary.failed_requests,
            "browser_runs": summary.browser_runs,
            "http_requests": summary.http_requests,
            "websocket_connections": summary.websocket_connections,
            "websocket_messages": summary.websocket_messages,
            "duration_seconds": summary.duration_seconds,
            "requests_per_second": summary.requests_per_second,
            "avg_latency_ms": summary.avg_latency_ms,
            "p50_latency_ms": summary.p50_latency_ms,
            "p95_latency_ms": summary.p95_latency_ms,
            "p99_latency_ms": summary.p99_latency_ms,
            "status_code_counts": summary.status_code_counts,
            "capacity_profile": (
                summary.capacity_profile.model_dump(mode="json")
                if summary.capacity_profile
                else None
            ),
            "endpoint_metrics": {
                k: v.model_dump(mode="json")
                for k, v in summary.endpoint_metrics.items()
            },
        }

    def _deterministic_fallback_narrative(
        self,
        application_name: str,
        summary: ExecutionSummary,
        validation: ValidationSummary,
    ) -> LLMAnalysisNarrative:
        has_critical_failure = any(
            not check.passed and check.severity == "critical"
            for check in validation.checks
        )
        verdict: Literal["pass", "degraded", "fail"] = (
            "fail"
            if has_critical_failure
            else ("degraded" if not validation.overall_passed else "pass")
        )

        findings = [
            f"Executed {summary.total_requests} interactions at "
            f"{summary.requests_per_second} RPS (p95={summary.p95_latency_ms}ms, "
            f"error_rate={validation.error_rate * 100:.2f}%)."
        ]
        if summary.capacity_profile and summary.capacity_profile.capacity_verdict:
            findings.append(summary.capacity_profile.capacity_verdict)
        for check in validation.checks:
            if not check.passed:
                findings.append(f"[{check.severity}] {check.check_name}: {check.details}")

        bottlenecks = [
            f"Endpoint exceeded p95 latency SLO: {ep}"
            for ep in validation.slow_endpoints
        ]
        root_causes = list(summary.errors[:10])
        recommendations = []
        if validation.server_error_count > 0:
            recommendations.append(
                "Investigate server-side 5xx exceptions observed during concurrent load."
            )
        if validation.slow_endpoints:
            recommendations.append(
                "Profile database queries, locking, or external calls on slow endpoints."
            )
        if validation.failed_scenarios:
            recommendations.append(
                f"Review failed scenario handlers: {', '.join(validation.failed_scenarios)}."
            )
        if not recommendations:
            recommendations.append(
                "All deterministic checks passed within configured Target limits."
            )

        return LLMAnalysisNarrative(
            executive_summary=(
                f"{application_name} completed testing with verdict '{verdict}': "
                f"{validation.passed_checks}/{validation.total_checks} validation checks passed."
            ),
            overall_verdict=verdict,
            key_findings=findings,
            bottlenecks=bottlenecks,
            root_causes=root_causes,
            recommendations=recommendations,
        )

    async def generate(
        self,
        campaign_id: str,
        campaign_name: str,
        application_name: str,
        target: dict,
        execution_summary: ExecutionSummary | dict,
        validation_summary: ValidationSummary | dict,
    ) -> CampaignReport:
        summary = (
            execution_summary
            if isinstance(execution_summary, ExecutionSummary)
            else ExecutionSummary.model_validate(execution_summary)
        )
        validation = (
            validation_summary
            if isinstance(validation_summary, ValidationSummary)
            else ValidationSummary.model_validate(validation_summary)
        )

        metrics_snapshot = self._build_metrics_snapshot(summary)
        evidence_payload = {
            "campaign_name": campaign_name,
            "application_name": application_name,
            "target_objective": target.get("objective"),
            "metrics_snapshot": metrics_snapshot,
            "sample_errors": summary.errors[:20],
            "validation_summary": validation.model_dump(mode="json"),
        }

        request = LLMRequest(
            messages=[
                LLMMessage(
                    role="system",
                    content=ANALYSIS_REPORT_SYSTEM_PROMPT,
                ),
                LLMMessage(
                    role="user",
                    content=(
                        "Analyze these campaign execution and validation results:\n\n"
                        f"{json.dumps(evidence_payload, indent=2)}"
                    ),
                ),
            ],
            temperature=0.2,
            max_tokens=2048,
            response_format="json_object",
        )

        try:
            result = await self.gateway.generate_structured(
                request=request,
                output_schema=LLMAnalysisNarrative,
            )
            narrative = (
                result.data
                if isinstance(result.data, LLMAnalysisNarrative)
                else LLMAnalysisNarrative.model_validate(result.data)
            )
        except Exception as exc:
            logger.warning(
                "LLM narrative generation failed; using deterministic report fallback: %s",
                exc,
            )
            narrative = self._deterministic_fallback_narrative(
                application_name=application_name,
                summary=summary,
                validation=validation,
            )

        enforced_verdict = self._enforce_verdict(
            narrative.overall_verdict,
            validation,
        )

        return CampaignReport(
            campaign_id=campaign_id,
            campaign_name=campaign_name,
            application_name=application_name,
            overall_verdict=enforced_verdict,
            executive_summary=narrative.executive_summary,
            key_findings=narrative.key_findings,
            bottlenecks=narrative.bottlenecks,
            root_causes=narrative.root_causes,
            recommendations=narrative.recommendations,
            metrics_snapshot=metrics_snapshot,
            validation_summary=validation,
        )
