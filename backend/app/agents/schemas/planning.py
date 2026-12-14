from pydantic import BaseModel, Field

from app.agents.schemas.personas import Persona
from app.agents.schemas.scenarios import Scenario


class WorkflowDependency(BaseModel):
    """Defines ordering dependencies between discovered workflows/scenarios."""

    workflow_name: str
    depends_on: list[str] = Field(default_factory=list)
    execution_order: int = Field(default=1, ge=1)
    rationale: str | None = None


class PersonaWorkloadAllocation(BaseModel):
    """Deterministic traffic allocation assigned to a single persona."""

    persona_name: str
    credential_role: str | None = None
    virtual_users: int = Field(ge=1)
    requests_per_second: float = Field(gt=0.0)
    think_time_ms: int = Field(default=1000, ge=0, le=60000)
    scenario_names: list[str] = Field(default_factory=list)


class WorkloadModel(BaseModel):
    """Bounded load distribution derived from Target safety limits and personas."""

    total_virtual_users: int = Field(ge=0)
    target_requests_per_second: float = Field(ge=0.0)
    duration_seconds: int = Field(ge=1)
    persona_allocations: list[PersonaWorkloadAllocation] = Field(
        default_factory=list
    )
    notes: str | None = None


class LLMPlanningDraft(BaseModel):
    """Raw structured output returned by the LLM before deterministic validation."""

    scenarios: list[Scenario] = Field(default_factory=list)
    personas: list[Persona] = Field(default_factory=list)
    workflow_dependencies: list[WorkflowDependency] = Field(
        default_factory=list
    )
    planning_summary: str | None = None


class PlanningResult(BaseModel):
    """Validated test plan ready for human approval."""

    application_name: str
    scenarios: list[Scenario] = Field(default_factory=list)
    personas: list[Persona] = Field(default_factory=list)
    workflow_dependencies: list[WorkflowDependency] = Field(
        default_factory=list
    )
    workload_model: WorkloadModel
    rejected_scenarios: list[str] = Field(default_factory=list)
    planning_summary: str | None = None
