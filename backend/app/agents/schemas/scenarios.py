from enum import Enum
from typing import Literal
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


class ScenarioAction(str, Enum):
    NAVIGATE = "navigate"
    FILL = "fill"
    CLICK = "click"
    SELECT = "select"
    ASSERT_VISIBLE = "assert_visible"
    ASSERT_TEXT = "assert_text"


class CredentialField(str, Enum):
    USERNAME = "username"
    PASSWORD = "password"
    TOKEN = "token"


class ScenarioStep(BaseModel):
    action: str
    description: str
    expected_result: str
    operation: ScenarioAction = ScenarioAction.NAVIGATE
    selector: str | None = None
    value: str | None = None
    credential_field: CredentialField | None = None


class Scenario(BaseModel):
    name: str
    description: str
    scenario_type: ScenarioType
    priority: ScenarioPriority = ScenarioPriority.MEDIUM
    steps: list[ScenarioStep] = Field(default_factory=list)
    preconditions: list[str] = Field(default_factory=list)
    depends_on: list[str] = Field(default_factory=list)
    required_persona: str | None = None
    target_workflow: str | None = None
    target_pages: list[str] = Field(default_factory=list)
    target_endpoints: list[str] = Field(default_factory=list)
    expected_outcome: str
    source_evidence: list[str] = Field(default_factory=list)
