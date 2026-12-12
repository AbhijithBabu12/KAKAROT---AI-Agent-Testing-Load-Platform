
from enum import Enum
from pydantic import BaseModel, Field, HttpUrl


class EvidenceType(str, Enum):
    OBSERVED = "observed"
    INFERRED = "inferred"


class DiscoveryEvidence(BaseModel):
    """
    Describes the evidence supporting a discovery.
    """

    evidence_type: EvidenceType

    source: str = Field(
        ...,
        description="Where the evidence came from"
    )

    description: str = Field(
        ...,
        description="What was observed or inferred"
    )

    confidence: float = Field(
        default=1.0,
        ge=0.0,
        le=1.0
    )


class PageInfo(BaseModel):
    """
    Represents a discovered website page.
    """

    name: str

    url: HttpUrl

    title: str | None = None

    description: str | None = None

    elements: list[str] = Field(default_factory=list)

    evidence: list[DiscoveryEvidence] = Field(
        default_factory=list
    )


class APIEndpoint(BaseModel):
    """
    Represents a discovered HTTP API endpoint.
    """

    path: str

    method: str

    description: str | None = None

    request_content_type: str | None = None

    response_content_type: str | None = None

    authentication_required: bool | None = None

    evidence: list[DiscoveryEvidence] = Field(
        default_factory=list
    )


class Workflow(BaseModel):
    """
    Represents a sequence of user actions.
    """

    name: str

    description: str

    steps: list[str] = Field(default_factory=list)

    related_pages: list[str] = Field(default_factory=list)

    related_endpoints: list[str] = Field(default_factory=list)

    evidence: list[DiscoveryEvidence] = Field(
        default_factory=list
    )


class WebSocketInfo(BaseModel):
    """
    Represents a discovered WebSocket connection.
    """

    url: str

    purpose: str | None = None

    message_types: list[str] = Field(
        default_factory=list
    )

    evidence: list[DiscoveryEvidence] = Field(
        default_factory=list
    )


class AuthenticationInfo(BaseModel):
    """
    Represents the application's authentication mechanism.
    """

    authentication_type: str

    login_url: HttpUrl | None = None

    token_location: str | None = None

    session_based: bool = False

    evidence: list[DiscoveryEvidence] = Field(
        default_factory=list
    )


class ApplicationMap(BaseModel):
    """
    Complete structured representation of a discovered application.
    """

    application_name: str

    base_url: HttpUrl

    pages: list[PageInfo] = Field(default_factory=list)

    api_endpoints: list[APIEndpoint] = Field(
        default_factory=list
    )

    workflows: list[Workflow] = Field(default_factory=list)

    websocket_connections: list[WebSocketInfo] = Field(
        default_factory=list
    )

    authentication: AuthenticationInfo | None = None

    discovery_summary: str | None = None