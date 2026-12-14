from typing import Any, TypedDict


class KakarotState(TypedDict):

    # Campaign information
    campaign_id: str
    campaign_name: str

    # Target application
    target: dict[str, Any]

    # Discovery
    discovery_result: dict[str, Any] | None
    application_map: dict[str, Any] | None
    discovery_status: str

    # Planning
    scenarios: list[dict[str, Any]]
    personas: list[dict[str, Any]]
    workflow_dependencies: list[dict[str, Any]]
    workload_model: dict[str, Any] | None
    planning_result: dict[str, Any] | None

    # Approval
    approved: bool

    # Safety
    safety_approved: bool
    safety_result: dict[str, Any] | None

    # Execution
    execution_results: dict[str, Any] | None

    # Validation
    validation_results: dict[str, Any] | None

    # Analysis
    final_report: dict[str, Any] | None

    # Workflow tracking
    current_stage: str
    stage_status: dict[str, str]

    # Error tracking
    error: str | None
