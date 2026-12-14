import asyncio
from types import SimpleNamespace
import time

from fastapi import FastAPI
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver
import pytest

from app.agents.core.graph import build_kakarot_graph
from app.agents.planning.engine import PlanningEngine
from app.agents.schemas.application import (
    APIEndpoint,
    ApplicationMap,
    AuthenticationInfo,
    DiscoveryEvidence,
    EvidenceType,
    PageInfo,
    WebSocketInfo,
    Workflow,
)
from app.agents.schemas.personas import Persona, PersonaType
from app.agents.schemas.planning import LLMPlanningDraft, WorkflowDependency
from app.agents.schemas.scenarios import (
    Scenario,
    ScenarioPriority,
    ScenarioStep,
    ScenarioType,
)
from app.agents.schemas.target import Target
from app.api.routes import campaigns
from app.api.routes.campaigns import get_campaign_service
from app.campaigns.database import CampaignDatabase
from app.campaigns.repository import CampaignRepository
from app.campaigns.service import CampaignService
from app.campaigns.task_manager import CampaignTaskManager


class MockPlanningGateway:
    def __init__(self, draft: LLMPlanningDraft | Exception):
        self.draft = draft
        self.request = None
        self.calls = 0

    async def generate_structured(self, request, output_schema):
        self.calls += 1
        self.request = request
        if isinstance(self.draft, Exception):
            raise self.draft
        return SimpleNamespace(data=self.draft, response=None)


def make_ipl_target(max_vus: int = 10, max_rps: int = 8) -> Target:
    return Target(
        name="IPL Auction",
        target_url="https://auction.example.com",
        objective="Test login, live bidding, negative bid validation, and concurrent load.",
        credential_refs={"bidder_1": "ENV_BIDDER_1", "bidder_2": "ENV_BIDDER_2"},
        max_virtual_users=max_vus,
        max_requests_per_second=max_rps,
        max_duration_seconds=60,
    )


def make_ipl_app_map() -> ApplicationMap:
    return ApplicationMap(
        application_name="IPL Auction",
        base_url="https://auction.example.com/",
        pages=[
            PageInfo(
                name="Login",
                url="https://auction.example.com/login",
                elements=["Form: POST /api/auth/login", "Button: Sign In"],
            ),
            PageInfo(
                name="Auction Room",
                url="https://auction.example.com/room",
                elements=["Button: Place Bid"],
            ),
        ],
        api_endpoints=[
            APIEndpoint(
                path="/api/auth/login",
                method="POST",
                description="Authenticate bidder",
            ),
            APIEndpoint(
                path="/api/auction/bid",
                method="POST",
                description="Submit player bid",
            ),
        ],
        workflows=[
            Workflow(
                name="Bidder Login",
                description="Authenticate user before entering auction",
                steps=["Open /login", "Submit credentials"],
                related_pages=["https://auction.example.com/login"],
                related_endpoints=["/api/auth/login"],
            ),
            Workflow(
                name="Live Bidding",
                description="Submit bids on active players",
                steps=["Open /room", "Submit bid"],
                related_pages=["https://auction.example.com/room"],
                related_endpoints=["/api/auction/bid"],
            ),
        ],
        websocket_connections=[
            WebSocketInfo(
                url="wss://auction.example.com/ws/auction",
                purpose="Broadcast live highest bid updates",
            )
        ],
        authentication=AuthenticationInfo(
            authentication_type="jwt",
            login_url="https://auction.example.com/login",
            evidence=[
                DiscoveryEvidence(
                    evidence_type=EvidenceType.OBSERVED,
                    source="page:https://auction.example.com/login",
                    description="Observed login page",
                )
            ],
        ),
        discovery_summary="IPL Auction app with JWT auth, REST bidding, and WebSocket updates.",
    )


def make_sample_draft() -> LLMPlanningDraft:
    return LLMPlanningDraft(
        scenarios=[
            Scenario(
                name="Place Valid Bid",
                description="Authenticated bidder places a valid bid.",
                scenario_type=ScenarioType.FUNCTIONAL,
                priority=ScenarioPriority.CRITICAL,
                depends_on=["Bidder Login"],
                required_persona="Active Bidder",
                target_workflow="Live Bidding",
                target_pages=["https://auction.example.com/room"],
                target_endpoints=["POST /api/auction/bid"],
                steps=[
                    ScenarioStep(
                        action="POST /api/auction/bid",
                        description="Submit bid above current price",
                        expected_result="200 OK with updated highest bidder",
                    )
                ],
                expected_outcome="Bid accepted and broadcast over WebSocket",
                source_evidence=[
                    "POST /api/auction/bid",
                    "wss://auction.example.com/ws/auction",
                ],
            ),
            Scenario(
                name="Bidder Login",
                description="Sign in using bidder credentials.",
                scenario_type=ScenarioType.FUNCTIONAL,
                priority=ScenarioPriority.CRITICAL,
                required_persona="Active Bidder",
                target_workflow="Bidder Login",
                target_pages=["https://auction.example.com/login"],
                target_endpoints=["POST /api/auth/login"],
                steps=[
                    ScenarioStep(
                        action="POST /api/auth/login",
                        description="Authenticate test bidder",
                        expected_result="Receive auth token",
                    )
                ],
                expected_outcome="User authenticated",
                source_evidence=["https://auction.example.com/login"],
            ),
            Scenario(
                name="Negative Bid Rejected",
                description="Submit zero or negative bid amount.",
                scenario_type=ScenarioType.NEGATIVE,
                priority=ScenarioPriority.HIGH,
                depends_on=["Bidder Login"],
                required_persona="Aggressive Bidder",
                target_endpoints=["POST /api/auction/bid"],
                expected_outcome="400 Bad Request returned",
                source_evidence=["/api/auction/bid"],
            ),
            Scenario(
                name="Bid Over Remaining Purse Edge Case",
                description="Bid exactly exceeding team purse boundary.",
                scenario_type=ScenarioType.EDGE_CASE,
                priority=ScenarioPriority.HIGH,
                depends_on=["Bidder Login"],
                required_persona="Aggressive Bidder",
                target_endpoints=["POST /api/auction/bid"],
                expected_outcome="Bid rejected with insufficient purse error",
                source_evidence=["workflow:Live Bidding"],
            ),
        ],
        personas=[
            Persona(
                name="Active Bidder",
                persona_type=PersonaType.AUTHENTICATED_USER,
                description="Regular bidder placing steady bids",
                authentication_required=True,
                target_virtual_users=4,
                scenarios=["Bidder Login", "Place Valid Bid"],
                behavior_description="Steady bidding every 1-2s",
            ),
            Persona(
                name="Aggressive Bidder",
                persona_type=PersonaType.AUTHENTICATED_USER,
                description="Competitive bidder testing rapid and invalid bids",
                authentication_required=True,
                target_virtual_users=3,
                scenarios=["Negative Bid Rejected", "Bid Over Remaining Purse Edge Case"],
                behavior_description="Aggressive rapid bids",
            ),
        ],
        workflow_dependencies=[
            WorkflowDependency(
                workflow_name="Live Bidding",
                depends_on=["Bidder Login"],
                rationale="Must authenticate before bidding",
            ),
            WorkflowDependency(
                workflow_name="Bidder Login",
                depends_on=[],
                rationale="Entry workflow",
            ),
        ],
        planning_summary="Covers login, positive/negative/edge-case bidding, and live WS checks.",
    )


async def test_planning_engine_generates_grounded_plan_and_workload():
    gateway = MockPlanningGateway(make_sample_draft())
    engine = PlanningEngine(gateway)

    result = await engine.plan(make_ipl_app_map(), make_ipl_target())

    assert gateway.request.response_format == "json_object"
    assert len(result.scenarios) == 4
    assert result.rejected_scenarios == []

    # Bidder Login must be ordered before scenarios that depend on it.
    names = [s.name for s in result.scenarios]
    assert names.index("Bidder Login") < names.index("Place Valid Bid")
    assert names.index("Bidder Login") < names.index("Negative Bid Rejected")

    # Workflow dependencies should be topologically ordered.
    assert [w.workflow_name for w in result.workflow_dependencies] == [
        "Bidder Login",
        "Live Bidding",
    ]
    assert [w.execution_order for w in result.workflow_dependencies] == [1, 2]

    # Workload fits inside target limits.
    # Authenticated personas each use a distinct supplied account, so the
    # executable workload is capped to the two available credential roles.
    assert result.workload_model.total_virtual_users == 2
    assert result.workload_model.target_requests_per_second <= 8.0
    assert result.workload_model.duration_seconds == 60
    alloc_by_name = {
        a.persona_name: a for a in result.workload_model.persona_allocations
    }
    assert alloc_by_name["Aggressive Bidder"].think_time_ms == 300


async def test_planning_engine_rejects_hallucinated_scenarios_and_targets():
    draft = LLMPlanningDraft(
        scenarios=[
            Scenario(
                name="Grounded Bid Scenario",
                description="Uses observed bid endpoint plus an invented endpoint.",
                scenario_type=ScenarioType.FUNCTIONAL,
                priority=ScenarioPriority.HIGH,
                target_pages=[
                    "https://auction.example.com/room",
                    "https://auction.example.com/invented-page",
                ],
                target_endpoints=[
                    "POST /api/auction/bid",
                    "DELETE /api/admin/nuke",
                ],
                expected_outcome="Bid succeeds",
                source_evidence=["POST /api/auction/bid"],
            ),
            Scenario(
                name="Invented Payment Checkout",
                description="Hallucinated payment feature.",
                scenario_type=ScenarioType.NEGATIVE,
                target_endpoints=["POST /api/payments/refund"],
                expected_outcome="Refund fails",
                source_evidence=["/api/payments/refund"],
            ),
        ],
        personas=[],
        workflow_dependencies=[
            WorkflowDependency(
                workflow_name="Invented Workflow",
                depends_on=["Bidder Login"],
            )
        ],
    )

    engine = PlanningEngine(MockPlanningGateway(draft))
    result = await engine.plan(make_ipl_app_map(), make_ipl_target())

    assert [s.name for s in result.scenarios] == ["Grounded Bid Scenario"]
    assert result.scenarios[0].target_pages == ["https://auction.example.com/room"]
    assert result.scenarios[0].target_endpoints == ["POST /api/auction/bid"]
    assert len(result.rejected_scenarios) == 1
    assert "Invented Payment Checkout" in result.rejected_scenarios[0]
    assert result.workflow_dependencies == []


async def test_planning_engine_caps_workload_within_target_limits():
    draft = LLMPlanningDraft(
        scenarios=[make_sample_draft().scenarios[1]],
        personas=[
            Persona(
                name="Persona A",
                persona_type=PersonaType.AUTHENTICATED_USER,
                description="A",
                target_virtual_users=12,
                scenarios=["Bidder Login"],
                behavior_description="Standard user",
            ),
            Persona(
                name="Persona B",
                persona_type=PersonaType.AUTHENTICATED_USER,
                description="B",
                target_virtual_users=8,
                scenarios=["Bidder Login"],
                behavior_description="Casual user",
            ),
            Persona(
                name="Persona C",
                persona_type=PersonaType.ANONYMOUS_USER,
                description="C",
                target_virtual_users=5,
                scenarios=["Bidder Login"],
                behavior_description="Aggressive user",
            ),
        ],
    )

    # Target allows max 5 VUs and max 3 RPS.
    target = make_ipl_target(max_vus=5, max_rps=3)
    engine = PlanningEngine(MockPlanningGateway(draft))
    result = await engine.plan(make_ipl_app_map(), target)

    assert result.workload_model.total_virtual_users == 5
    assert sum(p.target_virtual_users for p in result.personas) == 5
    assert all(p.target_virtual_users >= 1 for p in result.personas)
    assert result.workload_model.target_requests_per_second <= 3.0


async def test_planning_node_integration_and_plan_inspection_api(tmp_path):
    db_path = str(tmp_path / "planning_api.db")
    db = CampaignDatabase(db_path)
    await db.initialize()
    repo = CampaignRepository(db_path)
    task_manager = CampaignTaskManager()
    locks = {}

    def ipl_discovery_node(state):
        return {
            "discovery_result": {"discovery_status": "completed", "pages_visited": 2},
            "discovery_status": "completed",
            "application_map": make_ipl_app_map().model_dump(mode="json"),
            "current_stage": "discovery",
            "error": None,
            "stage_status": {**state["stage_status"], "discovery": "completed"},
        }

    gateway = MockPlanningGateway(make_sample_draft())
    graph = build_kakarot_graph(
        checkpointer=InMemorySaver(),
        llm_gateway=gateway,
        discovery_node_fn=ipl_discovery_node,
        execution_enabled=False,
    )

    app = FastAPI()
    app.include_router(campaigns.router, prefix="/api/v1/campaigns")
    app.dependency_overrides[get_campaign_service] = lambda: CampaignService(
        repository=repo,
        graph=graph,
        task_manager=task_manager,
        campaign_locks=locks,
    )

    with TestClient(app) as client:
        create_res = client.post(
            "/api/v1/campaigns",
            json={
                "name": "IPL Planning Campaign",
                "target": make_ipl_target().model_dump(mode="json"),
            },
        )
        assert create_res.status_code == 201
        campaign_id = create_res.json()["id"]

        assert client.post(f"/api/v1/campaigns/{campaign_id}/discover").status_code == 202

        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            status_res = client.get(f"/api/v1/campaigns/{campaign_id}")
            if status_res.json()["status"] == "awaiting_approval":
                break
            await asyncio.sleep(0.03)
        else:
            pytest.fail("Campaign did not reach awaiting_approval")

        plan_res = client.get(f"/api/v1/campaigns/{campaign_id}/plan")
        assert plan_res.status_code == 200
        plan_body = plan_res.json()
        assert plan_body["application_map"]["application_name"] == "IPL Auction"
        assert len(plan_body["scenarios"]) == 4
        assert len(plan_body["personas"]) == 2
        assert plan_body["workload_model"]["total_virtual_users"] == 2
        assert plan_body["stage_status"]["planning"] == "completed"

        approve_res = client.post(
            f"/api/v1/campaigns/{campaign_id}/approve",
            json={"approved": True, "feedback": "Looks solid"},
        )
        assert approve_res.status_code == 200
        assert approve_res.json()["campaign"]["status"] == "approved"

    await task_manager.shutdown()


async def test_planning_failure_sets_planning_failed_and_can_retry(tmp_path):
    db_path = str(tmp_path / "planning_failure.db")
    db = CampaignDatabase(db_path)
    await db.initialize()
    repo = CampaignRepository(db_path)
    task_manager = CampaignTaskManager()

    def ipl_discovery_node(state):
        return {
            "discovery_result": {"discovery_status": "completed", "pages_visited": 2},
            "discovery_status": "completed",
            "application_map": make_ipl_app_map().model_dump(mode="json"),
            "current_stage": "discovery",
            "error": None,
            "stage_status": {**state["stage_status"], "discovery": "completed"},
        }

    gateway = MockPlanningGateway(RuntimeError("LLM temporarily down"))
    graph = build_kakarot_graph(
        checkpointer=InMemorySaver(),
        llm_gateway=gateway,
        discovery_node_fn=ipl_discovery_node,
        execution_enabled=False,
    )

    service = CampaignService(
        repository=repo,
        graph=graph,
        task_manager=task_manager,
        campaign_locks={},
    )

    created = await service.create_campaign("Plan Fail", make_ipl_target())
    campaign_id = created["id"]
    await service.start_discovery(campaign_id)

    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        saved = await repo.get(campaign_id)
        if saved["status"] == "planning_failed":
            break
        await asyncio.sleep(0.03)
    else:
        pytest.fail("Campaign did not reach planning_failed")

    assert "LLM temporarily down" in saved["error"]

    # Recover by fixing gateway and calling retry_campaign.
    gateway.draft = make_sample_draft()
    await service.retry_campaign(campaign_id)

    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        recovered = await repo.get(campaign_id)
        if recovered["status"] == "awaiting_approval":
            break
        await asyncio.sleep(0.03)
    else:
        pytest.fail("Campaign did not recover to awaiting_approval")

    assert recovered["retry_count"] == 1
    await task_manager.shutdown()


def test_planning_assigns_one_unique_account_per_authenticated_persona():
    target = Target(
        name="Auction",
        target_url="https://auction.example.com",
        objective="Test separate bidder accounts and sessions.",
        credential_refs={"bidder_a": "A", "bidder_b": "B"},
        max_virtual_users=5,
        max_requests_per_second=5,
    )
    scenarios = [
        Scenario(
            name="Bid A",
            description="Bid as account A.",
            scenario_type=ScenarioType.FUNCTIONAL,
            required_persona="Bidder A",
            expected_outcome="Bid is accepted.",
        ),
        Scenario(
            name="Bid B",
            description="Bid as account B.",
            scenario_type=ScenarioType.FUNCTIONAL,
            required_persona="Bidder B",
            expected_outcome="Bid is accepted.",
        ),
    ]
    personas = [
        Persona(
            name="Bidder A",
            persona_type=PersonaType.AUTHENTICATED_USER,
            description="First bidder account.",
            behavior_description="Bids steadily.",
            authentication_required=True,
            target_virtual_users=3,
            credential_role="bidder_a",
            scenarios=["Bid A"],
        ),
        Persona(
            name="Bidder B",
            persona_type=PersonaType.AUTHENTICATED_USER,
            description="Second bidder account.",
            behavior_description="Bids steadily.",
            authentication_required=True,
            target_virtual_users=2,
            credential_role="bidder_b",
            scenarios=["Bid B"],
        ),
    ]

    validated, workload = PlanningEngine(None)._build_personas_and_workload(
        personas,
        scenarios,
        target,
    )

    assert {persona.credential_role for persona in validated} == {"bidder_a", "bidder_b"}
    assert [persona.target_virtual_users for persona in validated] == [1, 1]
    assert {allocation.credential_role for allocation in workload.persona_allocations} == {
        "bidder_a",
        "bidder_b",
    }
