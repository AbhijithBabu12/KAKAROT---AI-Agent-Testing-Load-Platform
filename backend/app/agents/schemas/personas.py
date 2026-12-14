from enum import Enum
from pydantic import BaseModel, Field


class PersonaType(str, Enum):
    ADMIN = "admin"
    AUTHENTICATED_USER = "authenticated_user"
    ANONYMOUS_USER = "anonymous_user"
    CUSTOM = "custom"


class Persona(BaseModel):
    name: str

    persona_type: PersonaType

    description: str

    role: str | None = None

    # Must match a Target.credential_refs key to run with that test account.
    credential_role: str | None = None

    authentication_required: bool = False

    target_virtual_users: int = Field(
        default=1,
        ge=1,
        le=100
    )

    scenarios: list[str] = Field(default_factory=list)

    behavior_description: str
