from types import SimpleNamespace

import pytest

from app.agents.discovery.application_mapper import ApplicationMapper

from app.agents.schemas.application import (
    ApplicationMap,
    APIEndpoint,
    Workflow,
)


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

        "requests": [
            {
                "url": "https://example.com/api/auction/bid",
                "method": "POST",
                "resource_type": "fetch",
            }
        ],

        "responses": [
            {
                "url": "https://example.com/api/auction/bid",
                "status": 200,
                "content_type": "application/json",
            }
        ],

        "failed_requests": [],
        "websockets": [
            {
                "url": "wss://example.com/ws/auction",
            }
        ],

        "discovery_status": "completed",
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

    result = await mapper.map_application(discovery_data)

    assert result.application_name == "Example Auction"

    assert len(result.pages) == 1

    assert len(result.api_endpoints) == 1

    assert result.api_endpoints[0].path == "/api/auction/bid"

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

    result = await mapper.map_application(discovery_data)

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

    result = await mapper.map_application(discovery_data)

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

    await mapper.map_application(discovery_data)

    assert gateway.request is not None

    assert gateway.request.response_format == "json_object"