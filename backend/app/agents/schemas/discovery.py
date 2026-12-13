from enum import Enum

from pydantic import BaseModel, Field, HttpUrl


class DiscoveryStatus(str, Enum):
    COMPLETED = "completed"
    PARTIAL = "partial"
    FAILED = "failed"


class DiscoveredPage(BaseModel):
    url: HttpUrl
    title: str | None = None
    status: int | None = None

    links: list[dict] = Field(default_factory=list)
    buttons: list[dict] = Field(default_factory=list)
    forms: list[dict] = Field(default_factory=list)
    headings: list[dict] = Field(default_factory=list)


class NetworkRequest(BaseModel):
    url: str
    method: str
    resource_type: str


class NetworkResponse(BaseModel):
    url: str
    status: int
    content_type: str | None = None


class FailedRequest(BaseModel):
    url: str
    method: str
    failure: str | None = None


class WebSocketConnection(BaseModel):
    url: str


class DiscoveryResult(BaseModel):
    target_url: HttpUrl

    visited_pages: list[DiscoveredPage] = Field(default_factory=list)

    network_requests: list[NetworkRequest] = Field(default_factory=list)
    network_responses: list[NetworkResponse] = Field(default_factory=list)

    failed_requests: list[FailedRequest] = Field(default_factory=list)
    websocket_connections: list[WebSocketConnection] = Field(default_factory=list)

    discovery_errors: list[str] = Field(default_factory=list)

    discovery_status: DiscoveryStatus = DiscoveryStatus.COMPLETED

    pages_visited: int = 0