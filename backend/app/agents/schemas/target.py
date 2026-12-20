from enum import Enum
from typing import Any, Literal

from pydantic import (
    BaseModel,
    Field,
    HttpUrl,
    field_validator,
    model_validator,
)


class TargetEnvironment(str, Enum):
    LOCAL = "local"
    DEVELOPMENT = "development"
    STAGING = "staging"
    PRODUCTION = "production"


class LoadProfile(str, Enum):
    STEP_RAMP = "step_ramp"
    STEADY = "steady"


class Target(BaseModel):
    """Represents an application that Kakarot is authorized to test."""

    name: str = Field(
        ...,
        min_length=2,
        max_length=100,
        description="Name of the application",
    )

    target_url: HttpUrl = Field(
        ...,
        description="Base URL of the application",
    )

    openapi_url: HttpUrl | None = Field(
        default=None,
        description="Optional OpenAPI/Swagger specification URL",
    )

    postman_collection: dict[str, Any] | None = Field(
        default=None,
        description="Optional Postman Collection v2.0/v2.1 JSON payload to seed API discovery",
    )

    environment: TargetEnvironment = Field(
        default=TargetEnvironment.STAGING,
    )

    allow_production: bool = Field(
        default=False,
        description="Explicit safety opt-in required when environment is production",
    )

    objective: str = Field(
        ...,
        min_length=10,
        max_length=1000,
        description="What Kakarot should investigate or test",
    )

    allowed_domains: list[str] = Field(
        default_factory=list,
        description="Domains explicitly permitted for testing",
    )

    credential_refs: dict[str, str] = Field(
        default_factory=dict,
        description="References to credentials stored securely (not raw secrets)",
    )

    # Safety & capacity probing limits
    load_profile: LoadProfile = Field(
        default=LoadProfile.STEP_RAMP,
        description="step_ramp probes increasing concurrency levels to find capacity limits",
    )

    max_virtual_users: int = Field(
        default=5,
        ge=1,
        le=500,
    )

    max_requests_per_second: int = Field(
        default=5,
        ge=1,
        le=200,
    )

    max_duration_seconds: int = Field(
        default=60,
        ge=1,
        le=600,
    )

    @field_validator("name", "objective", mode="before")
    @classmethod
    def strip_text_fields(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip()
        return value

    @field_validator("allowed_domains")
    @classmethod
    def normalize_domains(cls, domains: list[str]) -> list[str]:
        normalized = [
            domain.strip().lower()
            for domain in domains
            if domain.strip()
        ]
        return list(dict.fromkeys(normalized))

    @model_validator(mode="after")
    def validate_scope_and_safety(self) -> "Target":
        target_host = (self.target_url.host or "").lower()

        if not self.allowed_domains:
            if target_host:
                self.allowed_domains = [target_host]
        elif target_host and target_host not in self.allowed_domains:
            raise ValueError(
                f"target_url host '{target_host}' must be included in allowed_domains"
            )

        if self.environment == TargetEnvironment.PRODUCTION and not self.allow_production:
            raise ValueError(
                "Testing against production requires allow_production=True"
            )

        return self
