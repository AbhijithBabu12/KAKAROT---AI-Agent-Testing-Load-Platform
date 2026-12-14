import pytest
import asyncio
import time

from fastapi import FastAPI
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver

from app.api.routes import campaigns
from app.api.routes.campaigns import get_campaign_service
from app.campaigns.database import CampaignDatabase
from app.campaigns.repository import CampaignRepository
from app.campaigns.service import CampaignService
from app.campaigns.task_manager import CampaignTaskManager
from app.agents.core.graph import build_kakarot_graph


async def wait_for_campaign_status(
    client,
    campaign_id: str,
    expected_status: str,
    timeout: float = 5.0,
):

    deadline = time.monotonic() + timeout

    while time.monotonic() < deadline:

        response = client.get(
            f"/api/v1/campaigns/{campaign_id}"
        )

        assert response.status_code == 200

        campaign = response.json()

        if campaign["status"] == expected_status:
            return campaign

        await asyncio.sleep(0.05)

    raise TimeoutError(
        f"Campaign {campaign_id} did not reach "
        f"status '{expected_status}' within {timeout} seconds."
    )


def successful_discovery_node(state):

    return {
        "discovery_result": {
            "target_url": "https://example.com",
            "discovery_status": "completed",
            "pages_visited": 1,
        },
        "discovery_status": "completed",
        "application_map": {
            "application_name": "Test Application",
            "base_url": "https://example.com",
            "pages": [],
            "api_endpoints": [],
            "workflows": [],
            "websocket_connections": [],
            "authentication": None,
            "discovery_summary": "Test discovery",
        },
        "current_stage": "discovery",
        "error": None,
        "stage_status": {
            **state["stage_status"],
            "discovery": "completed",
        },
    }


@pytest.fixture
async def test_environment(tmp_path):

    database_path = tmp_path / "test_campaigns.db"

    database = CampaignDatabase(str(database_path))
    await database.initialize()

    repository = CampaignRepository(str(database_path))

    task_manager = CampaignTaskManager()

    graph = build_kakarot_graph(
        checkpointer=InMemorySaver(),
        discovery_node_fn=successful_discovery_node,
        execution_enabled=False,
    )

    service = CampaignService(
        repository=repository,
        graph=graph,
        task_manager=task_manager,
    )

    app = FastAPI()

    app.include_router(
        campaigns.router,
        prefix="/api/v1/campaigns",
    )

    app.dependency_overrides[get_campaign_service] = lambda: service

    yield app, repository, task_manager

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_create_campaign_api(test_environment):

    app, repository, task_manager = test_environment

    with TestClient(app) as client:

        response = client.post(
            "/api/v1/campaigns",
            json={
                "name": "IPL Auction Test",
                "target": {
                    "name": "IPL Auction Platform",
                    "target_url": "https://example.com",
                    "environment": "staging",
                    "objective": "Test the auction workflow and application pages.",
                },
            },
        )

        assert response.status_code == 201

        data = response.json()

        assert data["name"] == "IPL Auction Test"
        assert data["status"] == "created"
        assert data["id"] is not None

        # Verify persistence in SQLite
        saved = await repository.get(data["id"])

        assert saved is not None
        assert saved["name"] == "IPL Auction Test"


@pytest.mark.asyncio
async def test_list_campaigns_api(test_environment):

    app, repository, task_manager = test_environment

    await repository.create(
        campaign_id="campaign-list-001",
        name="Campaign One",
        target={"target_url": "https://example.com"},
    )

    with TestClient(app) as client:

        response = client.get("/api/v1/campaigns")

        assert response.status_code == 200
        assert len(response.json()) == 1


@pytest.mark.asyncio
async def test_get_nonexistent_campaign_api(test_environment):

    app, _, task_manager = test_environment

    with TestClient(app) as client:

        response = client.get(
            "/api/v1/campaigns/unknown-campaign"
        )

        assert response.status_code == 404


@pytest.mark.asyncio
async def test_delete_campaign_api(test_environment):
    app, repository, _ = test_environment
    campaign = await repository.create(
        campaign_id="campaign-delete-001",
        name="Campaign to delete",
        target={"target_url": "https://example.com"},
    )

    with TestClient(app) as client:
        response = client.delete(f"/api/v1/campaigns/{campaign['id']}")
        assert response.status_code == 200
        assert response.json() == {
            "campaign_id": campaign["id"],
            "deleted": True,
        }
        assert await repository.get(campaign["id"]) is None


@pytest.mark.asyncio
async def test_delete_active_campaign_is_rejected(test_environment):
    app, repository, _ = test_environment
    campaign = await repository.create(
        campaign_id="campaign-delete-active-001",
        name="Active campaign",
        target={"target_url": "https://example.com"},
    )
    await repository.update_status(
        campaign["id"],
        status="executing",
        current_stage="execution",
    )

    with TestClient(app) as client:
        response = client.delete(f"/api/v1/campaigns/{campaign['id']}")
        assert response.status_code == 409
        assert "Cancel the active campaign" in response.json()["detail"]
        assert await repository.get(campaign["id"]) is not None


@pytest.mark.asyncio
async def test_complete_campaign_approval_lifecycle(test_environment):

    app, repository, task_manager = test_environment

    with TestClient(app) as client:

        # 1. Create campaign
        create_response = client.post(
            "/api/v1/campaigns",
            json={
                "name": "Approval Lifecycle Test",
                "target": {
                    "name": "Test Application",
                    "target_url": "https://example.com",
                    "environment": "staging",
                    "objective": "Test the main application workflow.",
                },
            },
        )

        assert create_response.status_code == 201

        campaign_id = create_response.json()["id"]

        # 2. Start Discovery
        discovery_response = client.post(
            f"/api/v1/campaigns/{campaign_id}/discover"
        )

        assert discovery_response.status_code == 202
        assert discovery_response.json()["status"] == "discovering"

        # Wait for the background discovery task to finish
        await wait_for_campaign_status(
            client,
            campaign_id,
            expected_status="awaiting_approval",
        )

        # 3. Verify persisted status
        saved = await repository.get(campaign_id)

        assert saved["status"] == "awaiting_approval"

        # 4. Approve campaign
        approval_response = client.post(
            f"/api/v1/campaigns/{campaign_id}/approve",
            json={
                "approved": True,
                "feedback": "Approved for the next stage.",
            },
        )

        assert approval_response.status_code == 200

        approval_data = approval_response.json()

        assert approval_data["campaign"]["status"] == "approved"

        # 5. Verify workflow stopped safely
        assert (
            approval_data["workflow"]["stage_status"]["approval"]
            == "approved"
        )

        assert (
            approval_data["workflow"]["current_stage"]
            == "approval"
        )

        # 6. Verify persisted final status
        saved = await repository.get(campaign_id)

        assert saved["status"] == "approved"


@pytest.mark.asyncio
async def test_reject_campaign_api(test_environment):

    app, repository, task_manager = test_environment

    with TestClient(app) as client:

        create_response = client.post(
            "/api/v1/campaigns",
            json={
                "name": "Rejection Test",
                "target": {
                    "name": "Test Application",
                    "target_url": "https://example.com",
                    "environment": "staging",
                    "objective": "Test campaign rejection handling.",
                },
            },
        )

        campaign_id = create_response.json()["id"]

        discovery_response = client.post(
            f"/api/v1/campaigns/{campaign_id}/discover"
        )

        assert discovery_response.status_code == 202

        await wait_for_campaign_status(
            client,
            campaign_id,
            expected_status="awaiting_approval",
        )

        rejection_response = client.post(
            f"/api/v1/campaigns/{campaign_id}/approve",
            json={
                "approved": False,
                "feedback": "Rejected by reviewer.",
            },
        )

        assert rejection_response.status_code == 200

        assert (
            rejection_response.json()["campaign"]["status"]
            == "rejected"
        )

        saved = await repository.get(campaign_id)

        assert saved["status"] == "rejected"


@pytest.mark.asyncio
async def test_cannot_start_discovery_twice(test_environment):

    app, _, task_manager = test_environment

    with TestClient(app) as client:

        create_response = client.post(
            "/api/v1/campaigns",
            json={
                "name": "Duplicate Discovery Test",
                "target": {
                    "name": "Test Application",
                    "target_url": "https://example.com",
                    "environment": "staging",
                    "objective": "Test duplicate discovery prevention.",
                },
            },
        )

        campaign_id = create_response.json()["id"]

        first = client.post(
            f"/api/v1/campaigns/{campaign_id}/discover"
        )

        assert first.status_code == 202

        second = client.post(
            f"/api/v1/campaigns/{campaign_id}/discover"
        )

        assert second.status_code == 409

        await wait_for_campaign_status(
            client,
            campaign_id,
            expected_status="awaiting_approval",
        )
