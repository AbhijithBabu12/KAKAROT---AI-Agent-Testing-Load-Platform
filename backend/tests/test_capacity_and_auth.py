from pathlib import Path
import pytest

from app.agents.discovery.postman_parser import parse_postman_collection
from app.agents.schemas.execution import ExecutionRequestRecord
from app.agents.schemas.scenarios import ScenarioAction, ScenarioStep
from app.agents.schemas.target import LoadProfile, Target, TargetEnvironment
from app.campaigns.database import CampaignDatabase
from app.campaigns.repository import CampaignRepository
from app.execution.browser_worker import BrowserExecutionWorker
from app.execution.coordinator import ExecutionCoordinator
from app.execution.credentials import CredentialResolver
from app.execution.http_worker import compute_concurrency_steps


def test_parse_postman_collection_nested_and_variables():
    collection = {
        "info": {"name": "Auction API"},
        "variable": [{"key": "apiVersion", "value": "v1"}],
        "item": [
            {
                "name": "Auth Folder",
                "item": [
                    {
                        "name": "Login",
                        "request": {
                            "method": "POST",
                            "url": {"raw": "{{baseUrl}}/api/{{apiVersion}}/login"},
                            "header": [
                                {"key": "Content-Type", "value": "application/json"},
                                {"key": "X-Debug", "value": "1", "disabled": True},
                            ],
                            "body": {"mode": "raw", "raw": '{"email":"a@b.com"}'},
                        },
                    }
                ],
            },
            {
                "name": "List Players",
                "request": {
                    "method": "GET",
                    "url": {"path": ["api", "players"]},
                },
            },
        ],
    }

    parsed = parse_postman_collection(collection, "https://staging.example.com")
    assert len(parsed) == 2

    login_req, players_req = parsed
    assert login_req["method"] == "POST"
    assert login_req["url"] == "https://staging.example.com/api/v1/login"
    assert login_req["headers"] == {"Content-Type": "application/json"}
    assert login_req["body"] == '{"email":"a@b.com"}'

    assert players_req["method"] == "GET"
    assert players_req["url"] == "https://staging.example.com/api/players"


@pytest.mark.asyncio
async def test_campaign_secrets_persist_and_cascade(tmp_path: Path):
    db_path = tmp_path / "test_secrets.db"
    db = CampaignDatabase(str(db_path))
    await db.initialize()
    repo = CampaignRepository(str(db_path))

    await repo.create(
        campaign_id="camp-sec-1",
        name="Auth Test",
        target={
            "name": "App",
            "target_url": "https://example.com",
            "objective": "Login flow check",
        },
    )

    accounts = [
        {"role": "bidder", "username": "alice@example.com", "password": "secret-password"}
    ]
    await repo.save_secrets("camp-sec-1", accounts)

    loaded = await repo.get_secrets("camp-sec-1")
    assert len(loaded) == 1
    assert loaded[0]["role"] == "bidder"
    assert loaded[0]["username"] == "alice@example.com"
    assert loaded[0]["password"] == "secret-password"

    await repo.delete("camp-sec-1")
    assert await repo.get_secrets("camp-sec-1") == []


def test_credential_resolver_prioritizes_direct_test_accounts(monkeypatch):
    monkeypatch.setenv("ADMIN_PASS", "env-secret")
    resolver = CredentialResolver()

    resolved = resolver.resolve(
        credential_refs={"bidder": "vault:bidder", "admin": "env:ADMIN_PASS"},
        test_accounts=[
            {
                "role": "bidder",
                "username": "bidder1@test.com",
                "password": "direct-password",
            }
        ],
    )

    assert resolved["bidder"].username == "bidder1@test.com"
    assert resolved["bidder"].password == "direct-password"
    assert resolved["admin"].token == "env-secret"


def test_target_allows_higher_capacity_and_postman_collection():
    target = Target(
        name="IPL Auction",
        target_url="https://auction.example.com",
        environment=TargetEnvironment.STAGING,
        objective="Find breaking point under concurrent bidders.",
        max_virtual_users=250,
        max_requests_per_second=100,
        load_profile=LoadProfile.STEP_RAMP,
        postman_collection={"info": {"name": "API"}, "item": []},
    )
    assert target.max_virtual_users == 250
    assert target.load_profile == LoadProfile.STEP_RAMP
    assert target.postman_collection == {"info": {"name": "API"}, "item": []}


def test_compute_concurrency_steps():
    assert compute_concurrency_steps(20, LoadProfile.STEP_RAMP) == [5, 10, 15, 20]
    assert compute_concurrency_steps(1, LoadProfile.STEP_RAMP) == [1]
    assert compute_concurrency_steps(20, LoadProfile.STEADY) == [20]


def test_execution_coordinator_capacity_profile_and_ui_ok_counts():
    coordinator = ExecutionCoordinator()

    records = [
        # Successful UI actions have status_code=None -> should be "ui_ok", NOT "error"
        ExecutionRequestRecord(
            worker_type="browser",
            persona_name="Active Bidder",
            scenario_name="Login",
            method="UI_CLICK",
            url="https://example.com/",
            status_code=None,
            latency_ms=42.0,
            success=True,
        ),
        # Failed UI action with no HTTP status -> counted under "error"
        ExecutionRequestRecord(
            worker_type="browser",
            persona_name="Active Bidder",
            scenario_name="Login",
            method="UI_FILL",
            url="https://example.com/",
            status_code=None,
            latency_ms=50.0,
            success=False,
            error="Element missing",
        ),
        # Stage 1 (2 users): fast & 0% error
        ExecutionRequestRecord(
            worker_type="http",
            persona_name="Active Bidder",
            scenario_name="Load",
            method="GET",
            url="https://example.com/api",
            status_code=200,
            latency_ms=110.0,
            success=True,
            concurrency_level=2,
        ),
        ExecutionRequestRecord(
            worker_type="http",
            persona_name="Active Bidder",
            scenario_name="Load",
            method="GET",
            url="https://example.com/api",
            status_code=200,
            latency_ms=130.0,
            success=True,
            concurrency_level=2,
        ),
        # Stage 2 (10 users): high latency (> 1500ms) + 500 error -> breaking point
        ExecutionRequestRecord(
            worker_type="http",
            persona_name="Active Bidder",
            scenario_name="Load",
            method="GET",
            url="https://example.com/api",
            status_code=500,
            latency_ms=2100.0,
            success=False,
            concurrency_level=10,
            error="HTTP 500",
        ),
    ]

    summary = coordinator._aggregate(
        records=records,
        browser_count=2,
        http_count=3,
        ws_count=0,
        ws_messages=0,
        duration_seconds=1.0,
    )

    assert summary.status_code_counts.get("ui_ok") == 1
    assert summary.status_code_counts.get("error") == 1
    assert summary.status_code_counts.get("500") == 1
    assert summary.failed_requests == 2
    assert summary.capacity_profile is not None
    assert summary.capacity_profile.recommended_max_concurrent_users == 2
    assert summary.capacity_profile.breaking_point_users == 10
    assert summary.capacity_profile.max_tested_users == 10
    assert len(summary.capacity_profile.stages) == 2


class _FakeSelectLocator:
    def __init__(self) -> None:
        self.selected: str | None = None
        self.filled: str | None = None

    @property
    def first(self):
        return self

    async def wait_for(self, **_kwargs):
        return None

    async def scroll_into_view_if_needed(self, **_kwargs):
        return None

    async def evaluate(self, _script: str) -> str:
        return "select"

    async def select_option(self, value: str):
        self.selected = value

    async def fill(self, value: str):
        self.filled = value


class _FakePageForSelect:
    def __init__(self) -> None:
        self.url = "https://example.com/"
        self.select_locator = _FakeSelectLocator()

    def locator(self, _selector: str):
        return self.select_locator

    async def evaluate(self, _script: str):
        return "jwt-token-abc"


@pytest.mark.asyncio
async def test_browser_worker_auto_handles_select_and_extracts_storage_token():
    worker = BrowserExecutionWorker()
    page = _FakePageForSelect()

    step = ScenarioStep(
        action="Select category",
        description="Choose Food category",
        operation=ScenarioAction.FILL,
        selector="#category",
        value="Food",
        expected_result="Category Food is selected",
    )
    target = Target(
        name="Example App",
        target_url="https://example.com/",
        objective="Verify select control handling",
    )

    await worker._execute_step(
        page=page,
        step=step,
        credential=None,
        base_url="https://example.com/",
        target=target,
    )

    assert page.select_locator.selected == "Food"
    assert page.select_locator.filled is None

    token = await worker._extract_storage_token(page)
    assert token == "jwt-token-abc"


@pytest.mark.asyncio
async def test_discovery_node_filters_third_party_websockets_and_requests(monkeypatch):
    from app.agents.core import nodes as core_nodes

    captured_discovery: dict = {}

    async def fake_discover(self, target_url: str, login_credential=None):
        return {
            "target_url": target_url,
            "discovery_status": "completed",
            "pages_visited": 1,
            "pages": [{"url": target_url, "title": "Auction", "headings": [], "forms": [], "buttons": [], "links": []}],
            "network_requests": [
                {"url": "https://auction.example.com/api/players", "method": "GET", "resource_type": "fetch"},
                {"url": "https://xyz.supabase.co/rest/v1/players", "method": "GET", "resource_type": "fetch"},
            ],
            "network_responses": [],
            "websocket_connections": [
                {"url": "wss://auction.example.com/ws/live"},
                {"url": "wss://xyz.supabase.co/realtime/v1/websocket?apikey=jwt-token"},
            ],
            "errors": [],
        }

    class FakeMapper:
        def __init__(self, _gateway):
            pass

        async def map_application(self, discovery_data: dict, application_name: str):
            captured_discovery.update(discovery_data)
            from app.agents.schemas.application import ApplicationMap
            return ApplicationMap(
                application_name=application_name,
                base_url="https://auction.example.com/",
                pages=[],
                api_endpoints=[],
                websocket_connections=[],
                auth_mechanisms=[],
            )

    monkeypatch.setattr(core_nodes.WebsiteExplorer, "discover", fake_discover)
    monkeypatch.setattr(core_nodes, "ApplicationMapper", FakeMapper)

    node = core_nodes.create_discovery_node(gateway=None)
    state = {
        "target": {
            "name": "Auction",
            "target_url": "https://auction.example.com/",
            "objective": "Test auction workflows",
            "allowed_domains": ["auction.example.com"],
        },
        "stage_status": {},
    }
    await node(state)

    assert [r["url"] for r in captured_discovery["network_requests"]] == [
        "https://auction.example.com/api/players"
    ]
    assert [w["url"] for w in captured_discovery["websocket_connections"]] == [
        "wss://auction.example.com/ws/live"
    ]

