import asyncio
import time
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
import httpx
from langgraph.checkpoint.memory import InMemorySaver
import pytest

from app.agents.core.graph import build_kakarot_graph
from app.agents.core.nodes import create_execution_node
from app.agents.schemas.analysis import LLMAnalysisNarrative
from app.agents.schemas.application import (
    APIEndpoint,
    ApplicationMap,
    PageInfo,
    Workflow,
)
from app.agents.schemas.execution import (
    EndpointExecutionMetrics,
    ExecutionRequestRecord,
    ExecutionSummary,
)
from app.agents.schemas.personas import Persona, PersonaType
from app.agents.schemas.planning import LLMPlanningDraft
from app.agents.schemas.scenarios import Scenario, ScenarioPriority, ScenarioType
from app.agents.schemas.target import Target
from app.analysis.reporter import ReportGenerator
from app.analysis.validator import DeterministicValidator
from app.api.routes import campaigns
from app.api.routes.campaigns import get_campaign_service
from app.campaigns.database import CampaignDatabase
from app.campaigns.repository import CampaignRepository
from app.campaigns.service import CampaignService
from app.campaigns.task_manager import CampaignTaskManager
from app.execution.browser_worker import BrowserExecutionWorker
from app.execution.coordinator import ExecutionCoordinator
from app.execution.http_worker import HttpLoadWorker


def make_scenarios() -> list[Scenario]:
    return [
        Scenario(
            name="Bidder Login",
            description="Sign in",
            scenario_type=ScenarioType.FUNCTIONAL,
            priority=ScenarioPriority.CRITICAL,
            required_persona="Active Bidder",
            target_pages=["https://auction.example.com/login"],
            target_endpoints=["POST /api/auth/login"],
            expected_outcome="200 OK",
            source_evidence=["https://auction.example.com/login"],
        ),
        Scenario(
            name="Negative Bid Rejected",
            description="Reject negative bid",
            scenario_type=ScenarioType.NEGATIVE,
            priority=ScenarioPriority.HIGH,
            required_persona="Active Bidder",
            target_endpoints=["POST /api/auction/bid"],
            expected_outcome="400 Bad Request",
            source_evidence=["POST /api/auction/bid"],
        ),
    ]


# ------------------------------------------------------------------
# DeterministicValidator Tests
# ------------------------------------------------------------------


def test_validator_passes_healthy_execution():
    summary = ExecutionSummary(
        total_requests=10,
        successful_requests=10,
        failed_requests=0,
        browser_runs=1,
        http_requests=8,
        websocket_connections=1,
        websocket_messages=1,
        duration_seconds=1.5,
        requests_per_second=6.67,
        avg_latency_ms=45.0,
        p50_latency_ms=40.0,
        p95_latency_ms=110.0,
        p99_latency_ms=120.0,
        status_code_counts={"200": 5, "400": 4, "101": 1},
        endpoint_metrics={
            "POST https://auction.example.com/api/auction/bid": EndpointExecutionMetrics(
                total_requests=4,
                successful_requests=4,
                failed_requests=0,
                avg_latency_ms=40.0,
                p95_latency_ms=80.0,
            )
        },
        records=[
            ExecutionRequestRecord(
                scenario_name="Bidder Login",
                worker_type="http",
                method="POST",
                url="https://auction.example.com/api/auth/login",
                status_code=200,
                latency_ms=40.0,
                success=True,
            ),
            ExecutionRequestRecord(
                scenario_name="Negative Bid Rejected",
                worker_type="http",
                method="POST",
                url="https://auction.example.com/api/auction/bid",
                status_code=400,
                latency_ms=35.0,
                success=True,
            ),
            ExecutionRequestRecord(
                scenario_name="WebSocket Check",
                worker_type="websocket",
                method="WS",
                url="wss://auction.example.com/ws/auction",
                status_code=101,
                latency_ms=20.0,
                success=True,
            ),
        ],
    )

    validation = DeterministicValidator().validate(summary, make_scenarios())

    assert validation.overall_passed is True
    assert validation.failed_checks == 0
    assert validation.server_error_count == 0
    assert validation.failed_scenarios == []
    assert validation.slow_endpoints == []


def test_validator_flags_5xx_failed_scenarios_slow_endpoints_and_ws():
    summary = ExecutionSummary(
        total_requests=6,
        successful_requests=2,
        failed_requests=4,
        http_requests=5,
        websocket_connections=1,
        duration_seconds=2.0,
        requests_per_second=3.0,
        avg_latency_ms=700.0,
        p95_latency_ms=1850.0,
        status_code_counts={"200": 2, "500": 3, "error": 1},
        endpoint_metrics={
            "POST https://auction.example.com/api/auction/bid": EndpointExecutionMetrics(
                total_requests=3,
                successful_requests=0,
                failed_requests=3,
                avg_latency_ms=1500.0,
                p95_latency_ms=1850.0,
            )
        },
        records=[
            ExecutionRequestRecord(
                scenario_name="Bidder Login",
                worker_type="http",
                method="POST",
                url="https://auction.example.com/api/auth/login",
                status_code=500,
                latency_ms=300.0,
                success=False,
            ),
            ExecutionRequestRecord(
                scenario_name="Negative Bid Rejected",
                worker_type="http",
                method="POST",
                url="https://auction.example.com/api/auction/bid",
                status_code=500,
                latency_ms=1850.0,
                success=False,
            ),
            ExecutionRequestRecord(
                scenario_name="WebSocket Check",
                worker_type="websocket",
                method="WS",
                url="wss://auction.example.com/ws/auction",
                status_code=None,
                latency_ms=500.0,
                success=False,
                error="Connection refused",
            ),
        ],
    )

    validation = DeterministicValidator(latency_slo_ms=1000.0).validate(
        summary, make_scenarios()
    )

    assert validation.overall_passed is False
    assert validation.server_error_count == 3
    assert set(validation.failed_scenarios) == {
        "Bidder Login",
        "Negative Bid Rejected",
        "WebSocket Check",
    }
    assert validation.slow_endpoints == [
        "POST https://auction.example.com/api/auction/bid"
    ]
    checks_by_name = {c.check_name: c for c in validation.checks}
    assert checks_by_name["no_server_5xx_errors"].passed is False
    assert checks_by_name["functional_and_load_scenarios"].passed is False
    assert checks_by_name["negative_and_edge_case_handling"].passed is False
    assert checks_by_name["endpoint_p95_latency_slo"].passed is False
    assert checks_by_name["websocket_connection_stability"].passed is False


def test_validator_fails_on_zero_execution():
    validation = DeterministicValidator().validate(ExecutionSummary(), make_scenarios())

    assert validation.overall_passed is False
    checks_by_name = {c.check_name: c for c in validation.checks}
    assert checks_by_name["execution_coverage"].passed is False


# ------------------------------------------------------------------
# ReportGenerator Tests
# ------------------------------------------------------------------


async def test_report_generator_clamps_optimistic_verdict_on_critical_failure():
    summary = ExecutionSummary(
        total_requests=2,
        successful_requests=0,
        failed_requests=2,
        status_code_counts={"500": 2},
        records=[
            ExecutionRequestRecord(
                scenario_name="Bidder Login",
                worker_type="http",
                method="POST",
                url="https://auction.example.com/api/auth/login",
                status_code=500,
                latency_ms=50.0,
                success=False,
            )
        ],
    )
    validation = DeterministicValidator().validate(summary, make_scenarios())

    optimistic_llm = LLMAnalysisNarrative(
        executive_summary="Looks fine to me.",
        overall_verdict="pass",
        key_findings=["2 requests ran"],
    )

    class MockGateway:
        async def generate_structured(self, request, output_schema):
            return SimpleNamespace(data=optimistic_llm, response=None)

    report = await ReportGenerator(MockGateway()).generate(
        campaign_id="camp-1",
        campaign_name="IPL Test",
        application_name="IPL Auction",
        target={"objective": "Test login"},
        execution_summary=summary,
        validation_summary=validation,
    )

    assert report.overall_verdict == "fail"
    assert report.metrics_snapshot["total_requests"] == 2
    assert report.validation_summary.server_error_count == 2


async def test_report_generator_uses_deterministic_fallback_if_llm_fails():
    summary = ExecutionSummary(
        total_requests=5,
        successful_requests=5,
        failed_requests=0,
        requests_per_second=5.0,
        p95_latency_ms=1500.0,
        status_code_counts={"200": 5},
        endpoint_metrics={
            "GET https://auction.example.com/": EndpointExecutionMetrics(
                total_requests=5,
                successful_requests=5,
                failed_requests=0,
                avg_latency_ms=800.0,
                p95_latency_ms=1500.0,
            )
        },
    )
    validation = DeterministicValidator(latency_slo_ms=1000.0).validate(summary, [])

    class FailingGateway:
        async def generate_structured(self, request, output_schema):
            raise RuntimeError("All providers down")

    report = await ReportGenerator(FailingGateway()).generate(
        campaign_id="camp-2",
        campaign_name="IPL Fallback",
        application_name="IPL Auction",
        target={"objective": "Test latency"},
        execution_summary=summary,
        validation_summary=validation,
    )

    assert report.overall_verdict == "degraded"
    assert len(report.bottlenecks) == 1
    assert len(report.recommendations) >= 1


# ------------------------------------------------------------------
# Full End-to-End Pipeline -> GET /report
# ------------------------------------------------------------------


async def test_full_pipeline_generates_report_via_api(tmp_path, monkeypatch):
    monkeypatch.setenv("KAKAROT_TEST_BIDDER_TOKEN", "test-bidder-token")
    db_path = str(tmp_path / "c2_e2e.db")
    db = CampaignDatabase(db_path)
    await db.initialize()
    repo = CampaignRepository(db_path)
    task_manager = CampaignTaskManager()
    locks = {}

    target = Target(
        name="IPL Auction",
        target_url="https://auction.example.com",
        objective="Verify login, bidding validation, and report generation.",
        credential_refs={"bidder_1": "env:KAKAROT_TEST_BIDDER_TOKEN"},
        max_virtual_users=2,
        max_requests_per_second=20,
        max_duration_seconds=2,
    )
    app_map = ApplicationMap(
        application_name="IPL Auction",
        base_url="https://auction.example.com",
        pages=[PageInfo(name="Login", url="https://auction.example.com/login")],
        api_endpoints=[
            APIEndpoint(path="/api/auth/login", method="POST"),
            APIEndpoint(path="/api/auction/bid", method="POST"),
        ],
        workflows=[Workflow(name="Live Bidding", description="Bid", steps=["Login", "Bid"])],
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
                scenarios=["Bidder Login", "Negative Bid Rejected"],
                behavior_description="Steady bids",
            )
        ],
    )
    narrative = LLMAnalysisNarrative(
        executive_summary="All IPL auction workflows and negative bid checks passed.",
        overall_verdict="pass",
        key_findings=["Zero 5xx errors", "Negative bids rejected with HTTP 400"],
        bottlenecks=[],
        root_causes=[],
        recommendations=["Increase virtual users in staging soak test."],
    )

    class DualMockGateway:
        async def generate_structured(self, request, output_schema):
            if output_schema is LLMPlanningDraft:
                return SimpleNamespace(data=draft, response=None)
            if output_schema is LLMAnalysisNarrative:
                return SimpleNamespace(data=narrative, response=None)
            raise AssertionError(f"Unexpected schema: {output_schema}")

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
            browser_worker=BrowserExecutionWorker(browser_manager_factory=FakeBrowserManager),
            http_worker=HttpLoadWorker(http_client=client, max_iterations_per_user=2),
        )

        graph = build_kakarot_graph(
            checkpointer=InMemorySaver(),
            llm_gateway=DualMockGateway(),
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
                json={"name": "IPL Full Pipeline", "target": target.model_dump(mode="json")},
            )
            campaign_id = create_res.json()["id"]

            assert client_api.post(f"/api/v1/campaigns/{campaign_id}/discover").status_code == 202

            deadline = time.monotonic() + 5.0
            while time.monotonic() < deadline:
                if client_api.get(f"/api/v1/campaigns/{campaign_id}").json()["status"] == "awaiting_approval":
                    break
                await asyncio.sleep(0.03)
            else:
                pytest.fail("Campaign did not reach awaiting_approval")

            assert client_api.post(
                f"/api/v1/campaigns/{campaign_id}/approve",
                json={"approved": True},
            ).status_code == 202

            deadline = time.monotonic() + 5.0
            while time.monotonic() < deadline:
                if client_api.get(f"/api/v1/campaigns/{campaign_id}").json()["status"] == "completed":
                    break
                await asyncio.sleep(0.03)
            else:
                pytest.fail("Campaign did not reach completed")

            report_res = client_api.get(f"/api/v1/campaigns/{campaign_id}/report")
            assert report_res.status_code == 200
            body = report_res.json()

            assert body["stage_status"]["validation"] == "completed"
            assert body["stage_status"]["analysis"] == "completed"
            assert body["validation_results"]["overall_passed"] is True
            assert body["report"]["overall_verdict"] == "pass"
            assert body["report"]["executive_summary"] == narrative.executive_summary
            assert body["report"]["metrics_snapshot"]["total_requests"] >= 3

    await task_manager.shutdown()
