from types import SimpleNamespace

import pytest

from app.agents.discovery.application_mapper import ApplicationMapper

from app.agents.schemas.application import (
    ApplicationMap,
    APIEndpoint,
    Workflow,
)

from app.agents.schemas.discovery import DiscoveryStatus


class MockGateway:

    def __init__(self, response):
        self.response = response
        self.request = None

    async def generate_structured(
        self,
        request,
        output_schema,
    ):
        self.request = request

        return SimpleNamespace(
            data=self.response,
            response=None,
        )


@pytest.fixture
def discovery_data():

    return {
        "target_url": "https://example.com/",
        "visited_pages": [
            {
                "url": "https://example.com/",
                "title": "Example Auction",
                "status": 200,

                "links": [
                    {
                        "text": "Auctions",
                        "href": "https://example.com/auctions",
                    }
                ],

                "buttons": [
                    {
                        "text": "Place Bid",
                        "type": "submit",
                    }
                ],

                "forms": [],

                "headings": [
                    {
                        "tag": "H1",
                        "text": "Live Auction",
                    }
                ],
            }
        ],

        "network_requests": [
            {
                "url": "https://example.com/api/auction/bid",
                "method": "POST",
                "resource_type": "fetch",
            }
        ],

        "network_responses": [
            {
                "url": "https://example.com/api/auction/bid",
                "status": 200,
                "content_type": "application/json",
            }
        ],

        "failed_requests": [],

        "websocket_connections": [
            {
                "url": "wss://example.com/ws/auction",
            }
        ],

        "discovery_errors": [],
        "discovery_status": DiscoveryStatus.COMPLETED.value,
        "pages_visited": 1,
    }


@pytest.mark.asyncio
async def test_application_mapping(discovery_data):

    llm_map = ApplicationMap(
        application_name="Example Auction",
        base_url="https://example.com/",

        api_endpoints=[
            APIEndpoint(
                path="/api/auction/bid",
                method="POST",
                description="Place a bid",
            )
        ],

        workflows=[
            Workflow(
                name="Place Bid",
                description="User submits a bid.",
                steps=[
                    "Open auction",
                    "Enter bid",
                    "Submit bid",
                ],
            )
        ],
    )

    gateway = MockGateway(llm_map)

    mapper = ApplicationMapper(gateway)

    result = await mapper.map_application(
        discovery_data,
        application_name="Example Auction",
    )

    assert result.application_name == "Example Auction"
    assert len(result.pages) == 1
    assert len(result.api_endpoints) == 1

    assert result.api_endpoints[0].path == "/api/auction/bid"

    # No WebSocket was proposed by the LLM.
    assert len(result.websocket_connections) == 0

    assert result.pages[0].evidence[0].evidence_type.value == "observed"


@pytest.mark.asyncio
async def test_invented_endpoint_is_rejected(discovery_data):

    llm_map = ApplicationMap(
        application_name="Example Auction",
        base_url="https://example.com/",

        api_endpoints=[
            APIEndpoint(
                path="/api/auction/bid",
                method="POST",
            ),

            APIEndpoint(
                path="/api/auction/delete",
                method="DELETE",
            ),
        ],
    )

    gateway = MockGateway(llm_map)

    mapper = ApplicationMapper(gateway)

    result = await mapper.map_application(
        discovery_data,
        application_name="Example Auction",
    )

    # Only the endpoint observed by Playwright survives.
    assert len(result.api_endpoints) == 1

    assert result.api_endpoints[0].path == "/api/auction/bid"


@pytest.mark.asyncio
async def test_invented_websocket_is_rejected(discovery_data):

    llm_map = ApplicationMap(
        application_name="Example Auction",
        base_url="https://example.com/",

        websocket_connections=[
            {
                "url": "wss://example.com/ws/auction",
            },
            {
                "url": "wss://example.com/ws/admin",
            },
        ],
    )

    gateway = MockGateway(llm_map)

    mapper = ApplicationMapper(gateway)

    result = await mapper.map_application(
        discovery_data,
        application_name="Example Auction",
    )

    # Only the observed WebSocket survives.
    assert len(result.websocket_connections) == 1

    assert (
        result.websocket_connections[0].url
        == "wss://example.com/ws/auction"
    )


@pytest.mark.asyncio
async def test_mapper_sends_structured_request(discovery_data):

    llm_map = ApplicationMap(
        application_name="Example Auction",
        base_url="https://example.com/",
    )

    gateway = MockGateway(llm_map)

    mapper = ApplicationMapper(gateway)

    await mapper.map_application(
        discovery_data,
        application_name="Example Auction",
    )

    assert gateway.request is not None

    assert gateway.request.response_format == "json_object"


@pytest.mark.asyncio
async def test_mapper_detects_observed_login_form(discovery_data):
    discovery_data["visited_pages"][0]["title"] = "Sign In"
    discovery_data["visited_pages"][0]["forms"] = [
        {
            "action": "https://example.com/login",
            "method": "post",
            "fields": [
                {"id": "email", "name": "email", "type": "email"},
                {"id": "password", "name": "password", "type": "password"},
            ],
        }
    ]
    gateway = MockGateway(
        ApplicationMap(
            application_name="Example Auction",
            base_url="https://example.com/",
        )
    )

    result = await ApplicationMapper(gateway).map_application(
        discovery_data,
        application_name="Example Auction",
    )

    assert result.authentication is not None
    assert str(result.authentication.login_url) == "https://example.com/"
    assert any("selector=#password" in item for item in result.pages[0].elements)
