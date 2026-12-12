from enum import Enum
from pydantic import BaseModel, Field


class ScenarioPriority(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class ScenarioType(str, Enum):
    FUNCTIONAL = "functional"
    LOAD = "load"
    STRESS = "stress"
    NEGATIVE = "negative"
    EDGE_CASE = "edge_case"


class ScenarioStep(BaseModel):
    action: str

    description: str

    expected_result: str


class Scenario(BaseModel):
    name: str

    description: str

    scenario_type: ScenarioType

    priority: ScenarioPriority = ScenarioPriority.MEDIUM

    steps: list[ScenarioStep] = Field(default_factory=list)

    preconditions: list[str] = Field(default_factory=list)

    required_persona: str | None = None

    expected_outcome: str

    source_evidence: list[str] = Field(default_factory=list)