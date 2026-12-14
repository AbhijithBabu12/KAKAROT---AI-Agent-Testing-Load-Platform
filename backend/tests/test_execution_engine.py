import asyncio
from contextlib import asynccontextmanager
import time
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
import httpx
from langgraph.checkpoint.memory import InMemorySaver
import pytest

from app.agents.core.graph import build_kakarot_graph
from app.agents.core.nodes import create_execution_node
from app.agents.safety import evaluate_campaign_safety
from app.agents.schemas.analysis import LLMAnalysisNarrative
from app.agents.schemas.application import (
    APIEndpoint,
    ApplicationMap,
    PageInfo,
    WebSocketInfo,
    Workflow,
)
from app.agents.schemas.personas import Persona, PersonaType
from app.agents.schemas.planning import (
    LLMPlanningDraft,
    PersonaWorkloadAllocation,
    WorkloadModel,
)
from app.agents.schemas.scenarios import Scenario, ScenarioPriority, ScenarioType
from app.agents.schemas.target import Target
from app.api.routes import campaigns
from app.api.routes.campaigns import get_campaign_service
from app.campaigns.database import CampaignDatabase
from app.campaigns.repository import CampaignRepository
from app.campaigns.service import CampaignService
from app.campaigns.task_manager import CampaignTaskManager
from app.execution.browser_worker import BrowserExecutionWorker
from app.execution.coordinator import ExecutionCoordinator
from app.execution.credentials import CredentialResolver, ResolvedCredential
from app.execution.http_worker import HttpLoadWorker
from app.execution.websocket_worker import WebSocketWorker


def make_target() -> Target:
    return Target(
        name="IPL Auction",
        target_url="https://auction.example.com",
        objective="Test auction bidding workflows and concurrent load.",
        credential_refs={"bidder_1": "env:KAKAROT_TEST_BIDDER_TOKEN"},
        max_virtual_users=4,
        max_requests_per_second=20,
        max_duration_seconds=2,
    )


def make_scenarios() -> list[Scenario]:
    return [
        Scenario(
            name="Bidder Login Page",
            description="Open login page",
            scenario_type=ScenarioType.FUNCTIONAL,
            priority=ScenarioPriority.CRITICAL,
            required_persona="Active Bidder",
            target_pages=["https://auction.example.com/login"],
            target_endpoints=["POST /api/auth/login"],
            expected_outcome="200 OK",
            source_evidence=["https://auction.example.com/login"],
        ),
        Scenario(
            name="Invalid Bid Rejected",
            description="Submit negative bid",
            scenario_type=ScenarioType.NEGATIVE,
            priority=ScenarioPriority.HIGH,
            required_persona="Active Bidder",
            target_endpoints=["POST /api/auction/bid"],
            expected_outcome="400 Bad Request",
            source_evidence=["POST /api/auction/bid"],
        ),
    ]


# ------------------------------------------------------------------
# Safety Gate Tests
# ------------------------------------------------------------------


def test_safety_gate_approves_valid_plan_within_limits():
    target = make_target()
    workload = WorkloadModel(
        total_virtual_users=3,
        target_requests_per_second=5.0,
        duration_seconds=2,
        persona_allocations=[
            PersonaWorkloadAllocation(
                persona_name="Active Bidder",
                virtual_users=3,
                requests_per_second=5.0,
            )
        ],
    )
    app_map = ApplicationMap(
        application_name="IPL Auction",
        base_url="https://auction.example.com",
        websocket_connections=[
            WebSocketInfo(url="wss://auction.example.com/ws/auction")
        ],
    )

    result = evaluate_campaign_safety(
        target_data=target.model_dump(mode="json"),
        scenarios_data=[s.model_dump(mode="json") for s in make_scenarios()],
        workload_data=workload.model_dump(mode="json"),
        application_map_data=app_map.model_dump(mode="json"),
    )

    assert result.approved is True
    assert result.violations == []


def test_safety_gate_blocks_excessive_load_and_external_domains():
    target = make_target()
    excessive_workload = {
        "total_virtual_users": 50,
        "target_requests_per_second": 100.0,
        "duration_seconds": 60,
        "persona_allocations": [],
    }
    bad_scenario = Scenario(
        name="Out of Scope",
        description="Hits external domain",
        scenario_type=ScenarioType.FUNCTIONAL,
        target_pages=["https://evil.external.com/admin"],
        expected_outcome="Blocked",
    ).model_dump(mode="json")
    bad_app_map = {
        "websocket_connections": [{"url": "wss://evil.external.com/ws"}]
    }

    result = evaluate_campaign_safety(
        target_data=target.model_dump(mode="json"),
        scenarios_data=[bad_scenario],
        workload_data=excessive_workload,
        application_map_data=bad_app_map,
    )

    assert result.approved is False
    assert any("virtual users" in v for v in result.violations)
    assert any("RPS" in v for v in result.violations)
    assert any("evil.external.com/admin" in v for v in result.violations)
    assert any("wss://evil.external.com/ws" in v for v in result.violations)


# ------------------------------------------------------------------
# Credential Resolver Tests
# ------------------------------------------------------------------


def test_credential_resolver_supports_json_pair_and_token(monkeypatch):
    monkeypatch.setenv("CRED_JSON", '{"username": "virat", "password": "secret"}')
    monkeypatch.setenv("CRED_PAIR", "rohit:pass123")
    monkeypatch.setenv("CRED_TOKEN", "jwt-token-xyz")

    resolved = CredentialResolver.resolve(
        {
            "admin": "env:CRED_JSON",
            "bidder": "CRED_PAIR",
            "api_user": "env:CRED_TOKEN",
            "missing": "env:DOES_NOT_EXIST",
        }
    )

    assert resolved["admin"].username == "virat"
    assert resolved["admin"].password == "secret"
    assert resolved["bidder"].username == "rohit"
    assert resolved["bidder"].password == "pass123"
    assert resolved["api_user"].token == "jwt-token-xyz"
    assert "missing" not in resolved


# ------------------------------------------------------------------
# Execution Workers & Coordinator Tests
# ------------------------------------------------------------------


async def test_http_load_worker_executes_personas_and_skips_external_domains():
    seen_requests: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_requests.append((request.method, str(request.url)))
        if request.url.path == "/api/auction/bid":
            return httpx.Response(400, json={"error": "Negative bid"})
        return httpx.Response(200, json={"ok": True})

    target = make_target()
    scenarios = make_scenarios() + [
        Scenario(
            name="Blocked External",
            description="Should never be sent",
            scenario_type=ScenarioType.FUNCTIONAL,
            target_endpoints=["GET https://outside.example.org/leak"],
            expected_outcome="Skipped",
        )
    ]
    workload = WorkloadModel(
        total_virtual_users=2,
        target_requests_per_second=20.0,
        duration_seconds=2,
        persona_allocations=[
            PersonaWorkloadAllocation(
                persona_name="Active Bidder",
                virtual_users=2,
                requests_per_second=20.0,
                think_time_ms=10,
                scenario_names=["Bidder Login Page", "Invalid Bid Rejected"],
            )
        ],
    )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        worker = HttpLoadWorker(http_client=client, max_iterations_per_user=3)
        records = await worker.execute(
            target=target,
            scenarios=scenarios,
            workload=workload,
        )

    assert len(records) == 6
    assert all(r.success is True for r in records)
    assert all("outside.example.org" not in url for _, url in seen_requests)
    assert any(r.status_code == 400 and r.scenario_name == "Invalid Bid Rejected" for r in records)


async def test_execution_coordinator_combines_browser_http_and_websocket(monkeypatch):
    monkeypatch.setenv("KAKAROT_TEST_BIDDER_TOKEN", "secret-bearer")

    captured_headers: list[dict] = []
    captured_cookies: list[str] = []
    ws_messages_sent: list[str] = []

    class FakePage:
        async def goto(self, url, wait_until="domcontentloaded", timeout=15000):
            return SimpleNamespace(status=200)

    class FakeContext:
        async def cookies(self):
            return [{"name": "session_id", "value": "cookie-123"}]

    class FakeBrowserManager:
        def __init__(self):
            self.context = FakeContext()

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc_val, exc_tb):
            return None

        async def new_page(self):
            return FakePage()

    def http_handler(request: httpx.Request) -> httpx.Response:
        captured_headers.append(dict(request.headers))
        if "cookie" in request.headers:
            captured_cookies.append(request.headers["cookie"])
        return httpx.Response(200, json={"ok": True})

    @asynccontextmanager
    async def fake_ws_connect(url, open_timeout=5.0):
        class FakeWS:
            async def send(self, payload):
                ws_messages_sent.append(payload)

            async def recv(self):
                return '{"type":"pong"}'

        yield FakeWS()

    async with httpx.AsyncClient(transport=httpx.MockTransport(http_handler)) as client:
        coordinator = ExecutionCoordinator(
            browser_worker=BrowserExecutionWorker(
                browser_manager_factory=FakeBrowserManager
            ),
            http_worker=HttpLoadWorker(
                http_client=client,
                max_iterations_per_user=2,
            ),
            websocket_worker=WebSocketWorker(connect_fn=fake_ws_connect),
        )

        target = make_target()
        workload = WorkloadModel(
            total_virtual_users=2,
            target_requests_per_second=20.0,
            duration_seconds=2,
            persona_allocations=[
                PersonaWorkloadAllocation(
                    persona_name="Active Bidder",
                    credential_role="bidder_1",
                    virtual_users=2,
                    requests_per_second=20.0,
                    think_time_ms=10,
                    scenario_names=["Bidder Login Page"],
                )
            ],
        )
        app_map = ApplicationMap(
            application_name="IPL Auction",
            base_url="https://auction.example.com",
            websocket_connections=[
                WebSocketInfo(url="wss://auction.example.com/ws/auction")
            ],
        )

        summary = await coordinator.execute(
            target=target,
            scenarios=make_scenarios()[:1],
            workload=workload,
            application_map=app_map,
        )

    assert summary.browser_runs == 1
    assert summary.http_requests == 4
    assert summary.websocket_connections == 2
    assert summary.websocket_messages == 2
    assert summary.total_requests == 7
    assert summary.successful_requests == 7
    assert summary.failed_requests == 0
    assert summary.p95_latency_ms >= 0.0
    assert any(h.get("authorization") == "Bearer secret-bearer" for h in captured_headers)
    assert any("session_id=cookie-123" in c for c in captured_cookies)
    assert ws_messages_sent == ['{"type":"ping"}', '{"type":"ping"}']


async def test_http_worker_uses_credentials_and_cookies_per_persona():
    target = Target(
        name="Example",
        target_url="https://example.com",
        objective="Check separate authenticated test users.",
        credential_refs={"account_a": "A", "account_b": "B"},
        max_virtual_users=2,
        max_requests_per_second=10,
        max_duration_seconds=1,
    )
    scenario = Scenario(
        name="Read profile",
        description="Read the signed-in user's profile.",
        scenario_type=ScenarioType.FUNCTIONAL,
        target_endpoints=["GET /api/me"],
        expected_outcome="The request succeeds.",
    )
    captured = []

    def handler(request):
        captured.append((request.headers.get("authorization"), request.headers.get("cookie")))
        return httpx.Response(200)

    workload = WorkloadModel(
        total_virtual_users=2,
        target_requests_per_second=10,
        duration_seconds=1,
        persona_allocations=[
            PersonaWorkloadAllocation(
                persona_name="Account A",
                credential_role="account_a",
                virtual_users=1,
                requests_per_second=5,
                scenario_names=["Read profile"],
            ),
            PersonaWorkloadAllocation(
                persona_name="Account B",
                credential_role="account_b",
                virtual_users=1,
                requests_per_second=5,
                scenario_names=["Read profile"],
            ),
        ],
    )
    credentials = {
        "account_a": ResolvedCredential("account_a", token="token-a"),
        "account_b": ResolvedCredential("account_b", token="token-b"),
    }
    cookies = {
        "Account A": {"session": "session-a"},
        "Account B": {"session": "session-b"},
    }

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        records = await HttpLoadWorker(
            http_client=client,
            max_iterations_per_user=1,
        ).execute(target, [scenario], workload, credentials, cookies)

    assert len(records) == 2
    assert set(captured) == {
        ("Bearer token-a", "session=session-a"),
        ("Bearer token-b", "session=session-b"),
    }


# ------------------------------------------------------------------
# Full Pipeline Integration: Discovery -> Planning -> Approve (202) -> Safety -> Execution
# ------------------------------------------------------------------


async def test_end_to_end_approved_execution_and_results_api(tmp_path, monkeypatch):
    monkeypatch.setenv("KAKAROT_TEST_BIDDER_TOKEN", "test-bidder-token")
    db_path = str(tmp_path / "c1_e2e.db")
    db = CampaignDatabase(db_path)
    await db.initialize()
    repo = CampaignRepository(db_path)
    task_manager = CampaignTaskManager()
    locks = {}

    app_map = ApplicationMap(
        application_name="IPL Auction",
        base_url="https://auction.example.com",
        pages=[
            PageInfo(
                name="Login",
                url="https://auction.example.com/login",
                elements=["Button: Sign In"],
            )
        ],
        api_endpoints=[
            APIEndpoint(path="/api/auth/login", method="POST"),
            APIEndpoint(path="/api/auction/bid", method="POST"),
        ],
        workflows=[
            Workflow(
                name="Live Bidding",
                description="Place bid",
                steps=["Login", "Bid"],
            )
        ],
    )

    draft = LLMPlanningDraft(
        scenarios=make_scenarios(),
        personas=[
            Persona(
                name="Active Bidder",
                persona_type=PersonaType.AUTHENTICATED_USER,
                description="Regular bidder",
                authentication_required=True,
                target_virtual_users=2,
                scenarios=["Bidder Login Page", "Invalid Bid Rejected"],
                behavior_description="Steady bids",
            )
        ],
    )

    class MockGateway:
        async def generate_structured(self, request, output_schema):
            if output_schema is LLMAnalysisNarrative:
                return SimpleNamespace(
                    data=LLMAnalysisNarrative(
                        executive_summary="Execution checks passed.",
                        overall_verdict="pass",
                    ),
                    response=None,
                )
            return SimpleNamespace(data=draft, response=None)

    def fake_discovery_node(state):
        return {
            "discovery_result": {"discovery_status": "completed", "pages_visited": 1},
            "discovery_status": "completed",
            "application_map": app_map.model_dump(mode="json"),
            "current_stage": "discovery",
            "error": None,
            "stage_status": {**state["stage_status"], "discovery": "completed"},
        }

    def http_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/auction/bid":
            return httpx.Response(400)
        return httpx.Response(200)

    class FakePage:
        async def goto(self, url, wait_until="domcontentloaded", timeout=15000):
            return SimpleNamespace(status=200)

    class FakeBrowserManager:
        context = None

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc_val, exc_tb):
            return None

        async def new_page(self):
            return FakePage()

    async with httpx.AsyncClient(transport=httpx.MockTransport(http_handler)) as client:
        coordinator = ExecutionCoordinator(
            browser_worker=BrowserExecutionWorker(
                browser_manager_factory=FakeBrowserManager
            ),
            http_worker=HttpLoadWorker(
                http_client=client,
                max_iterations_per_user=2,
            ),
        )

        graph = build_kakarot_graph(
            checkpointer=InMemorySaver(),
            llm_gateway=MockGateway(),
            discovery_node_fn=fake_discovery_node,
            execution_node_fn=create_execution_node(coordinator),
            execution_enabled=True,
        )

        app = FastAPI()
        app.include_router(campaigns.router, prefix="/api/v1/campaigns")
        app.dependency_overrides[get_campaign_service] = lambda: CampaignService(
            repository=repo,
            graph=graph,
            task_manager=task_manager,
            campaign_locks=locks,
            execution_enabled=True,
        )

        with TestClient(app) as client_api:
            create_res = client_api.post(
                "/api/v1/campaigns",
                json={
                    "name": "IPL C1 Pipeline",
                    "target": make_target().model_dump(mode="json"),
                },
            )
            assert create_res.status_code == 201
            campaign_id = create_res.json()["id"]

            assert client_api.post(f"/api/v1/campaigns/{campaign_id}/discover").status_code == 202

            deadline = time.monotonic() + 5.0
            while time.monotonic() < deadline:
                if client_api.get(f"/api/v1/campaigns/{campaign_id}").json()["status"] == "awaiting_approval":
                    break
                await asyncio.sleep(0.03)
            else:
                pytest.fail("Campaign did not reach awaiting_approval")

            approve_res = client_api.post(
                f"/api/v1/campaigns/{campaign_id}/approve",
                json={"approved": True, "feedback": "Execute load test"},
            )
            assert approve_res.status_code == 202
            assert approve_res.json()["status"] == "executing"

            deadline = time.monotonic() + 5.0
            while time.monotonic() < deadline:
                if client_api.get(f"/api/v1/campaigns/{campaign_id}").json()["status"] == "completed":
                    break
                await asyncio.sleep(0.03)
            else:
                pytest.fail("Campaign did not reach completed")

            results_res = client_api.get(f"/api/v1/campaigns/{campaign_id}/results")
            assert results_res.status_code == 200
            body = results_res.json()
            assert body["safety_result"]["approved"] is True
            # One credential role is one isolated authenticated VU. The
            # browser smoke check plus two HTTP iterations produce at least
            # three records in this short integration scenario.
            assert body["execution_results"]["total_requests"] >= 3
            assert body["execution_results"]["browser_runs"] >= 1
            assert body["execution_results"]["http_requests"] >= 2
            assert body["execution_results"]["failed_requests"] == 0
            assert body["stage_status"]["safety"] == "approved"
            assert body["stage_status"]["execution"] == "completed"

    await task_manager.shutdown()


async def test_safety_gate_blocks_unsafe_campaign_during_async_execution(tmp_path):
    db_path = str(tmp_path / "c1_safety_block.db")
    db = CampaignDatabase(db_path)
    await db.initialize()
    repo = CampaignRepository(db_path)
    task_manager = CampaignTaskManager()

    executed = False

    def fake_discovery_node(state):
        return {
            "discovery_result": {"discovery_status": "completed", "pages_visited": 1},
            "discovery_status": "completed",
            "application_map": ApplicationMap(
                application_name="IPL Auction",
                base_url="https://auction.example.com",
            ).model_dump(mode="json"),
            "current_stage": "discovery",
            "error": None,
            "stage_status": {**state["stage_status"], "discovery": "completed"},
        }

    def unsafe_planning_node(state):
        return {
            "scenarios": [],
            "personas": [],
            "workflow_dependencies": [],
            "workload_model": {
                "total_virtual_users": 999,
                "target_requests_per_second": 500.0,
                "duration_seconds": 60,
                "persona_allocations": [],
            },
            "current_stage": "planning",
            "stage_status": {**state["stage_status"], "planning": "completed"},
        }

    async def spy_execution_node(state):
        nonlocal executed
        executed = True
        return {}

    class MockGateway:
        pass

    graph = build_kakarot_graph(
        checkpointer=InMemorySaver(),
        llm_gateway=MockGateway(),
        discovery_node_fn=fake_discovery_node,
        planning_node_fn=unsafe_planning_node,
        execution_node_fn=spy_execution_node,
        execution_enabled=True,
    )

    service = CampaignService(
        repository=repo,
        graph=graph,
        task_manager=task_manager,
        campaign_locks={},
        execution_enabled=True,
    )

    created = await service.create_campaign("Unsafe Plan", make_target())
    campaign_id = created["id"]
    await service.start_discovery(campaign_id)

    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        if (await repo.get(campaign_id))["status"] == "awaiting_approval":
            break
        await asyncio.sleep(0.03)
    else:
        pytest.fail("Campaign did not reach awaiting_approval")

    res = await service.approve_campaign(campaign_id, approved=True)
    assert res["status"] == "executing"

    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        saved = await repo.get(campaign_id)
        if saved["status"] == "safety_blocked":
            break
        await asyncio.sleep(0.03)
    else:
        pytest.fail("Campaign did not become safety_blocked")

    assert executed is False
    assert "exceed" in saved["error"]
    await task_manager.shutdown()
