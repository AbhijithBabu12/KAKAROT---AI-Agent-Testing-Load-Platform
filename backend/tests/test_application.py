import pytest
from pydantic import ValidationError

from app.agents.schemas.application import (
    ApplicationMap,
    PageInfo,
    APIEndpoint,
    Workflow,
    WebSocketInfo,
    AuthenticationInfo,
    DiscoveryEvidence,
    EvidenceType,
)


def test_valid_application_map():
    app = ApplicationMap(
        application_name="IPL Auction Platform",
        base_url="https://example.com",
        pages=[
            PageInfo(
                name="Auction Dashboard",
                url="https://example.com/dashboard",
                title="Auction Dashboard",
                elements=["Player List", "Place Bid Button"],
            )
        ],
        api_endpoints=[
            APIEndpoint(
                path="/api/auction/bid",
                method="POST",
                description="Places a bid",
            )
        ],
        workflows=[
            Workflow(
                name="Place Bid",
                description="User places a bid on a player",
                steps=["Login", "Open Auction", "Place Bid"],
            )
        ],
        websocket_connections=[
            WebSocketInfo(
                url="wss://example.com/ws/auction",
                purpose="Live auction updates",
            )
        ],
        authentication=AuthenticationInfo(
            authentication_type="JWT",
            token_location="Authorization header",
        ),
    )

    assert app.application_name == "IPL Auction Platform"
    assert len(app.pages) == 1
    assert len(app.api_endpoints) == 1
    assert len(app.workflows) == 1
    assert len(app.websocket_connections) == 1


def test_empty_discovery_results():
    app = ApplicationMap(
        application_name="Test Application",
        base_url="https://example.com",
    )

    assert app.pages == []
    assert app.api_endpoints == []
    assert app.workflows == []
    assert app.websocket_connections == []
    assert app.authentication is None


def test_invalid_evidence_confidence():
    with pytest.raises(ValidationError):
        DiscoveryEvidence(
            evidence_type=EvidenceType.OBSERVED,
            source="playwright",
            description="Observed a login button",
            confidence=1.5,
        )


def test_invalid_page_url():
    with pytest.raises(ValidationError):
        PageInfo(
            name="Dashboard",
            url="not-a-valid-url",
        )


def test_observed_and_inferred_evidence():
    observed = DiscoveryEvidence(
        evidence_type=EvidenceType.OBSERVED,
        source="playwright_network_capture",
        description="POST request observed",
        confidence=1.0,
    )

    inferred = DiscoveryEvidence(
        evidence_type=EvidenceType.INFERRED,
        source="llm_analysis",
        description="Possible bid cancellation endpoint",
        confidence=0.45,
    )

    assert observed.evidence_type == EvidenceType.OBSERVED
    assert inferred.evidence_type == EvidenceType.INFERRED