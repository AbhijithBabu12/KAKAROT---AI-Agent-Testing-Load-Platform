import pytest

from app.campaigns.database import CampaignDatabase
from app.campaigns.repository import CampaignRepository


@pytest.fixture
async def campaign_repository(tmp_path):
    database_path = tmp_path / "test_kakarot.db"

    database = CampaignDatabase(str(database_path))
    await database.initialize()

    return CampaignRepository(str(database_path))


@pytest.mark.asyncio
async def test_create_campaign(campaign_repository):
    target = {
        "name": "IPL Auction",
        "target_url": "https://example.com",
        "environment": "staging",
    }

    campaign = await campaign_repository.create(
        campaign_id="campaign-001",
        name="IPL Auction Test",
        target=target,
    )

    assert campaign["id"] == "campaign-001"
    assert campaign["name"] == "IPL Auction Test"
    assert campaign["target"] == target
    assert campaign["status"] == "created"
    assert campaign["current_stage"] == "created"


@pytest.mark.asyncio
async def test_get_nonexistent_campaign(campaign_repository):
    campaign = await campaign_repository.get("unknown-id")

    assert campaign is None


@pytest.mark.asyncio
async def test_update_campaign_status(campaign_repository):
    await campaign_repository.create(
        campaign_id="campaign-002",
        name="Test Campaign",
        target={"target_url": "https://example.com"},
    )

    campaign = await campaign_repository.update_status(
        campaign_id="campaign-002",
        status="running",
        current_stage="discovery",
    )

    assert campaign["status"] == "running"
    assert campaign["current_stage"] == "discovery"


@pytest.mark.asyncio
async def test_list_campaigns(campaign_repository):
    await campaign_repository.create(
        campaign_id="campaign-003",
        name="Campaign One",
        target={"target_url": "https://example.com"},
    )

    await campaign_repository.create(
        campaign_id="campaign-004",
        name="Campaign Two",
        target={"target_url": "https://example.org"},
    )

    campaigns = await campaign_repository.list_all()

    assert len(campaigns) == 2
    assert campaigns[0]["id"] == "campaign-004"