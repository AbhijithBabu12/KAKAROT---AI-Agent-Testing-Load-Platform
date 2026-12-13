from typing import TypedDict, Any


class KakarotState(TypedDict):
    """
    Shared state passed between Kakarot's LangGraph nodes.
    """

    # Campaign information
    campaign_id: str
    campaign_name: str

    # Target application
    target: dict[str, Any]

    # Discovery
    application_map: dict[str, Any] | None

    # Planning
    scenarios: list[dict[str, Any]]
    personas: list[dict[str, Any]]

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