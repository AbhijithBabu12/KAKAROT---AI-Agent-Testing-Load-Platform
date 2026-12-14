import asyncio
import time

import aiosqlite
from fastapi import FastAPI
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
import pytest

from app.agents.core.graph import build_kakarot_graph
from app.agents.schemas.target import Target
from app.api.routes import campaigns
from app.api.routes.campaigns import get_campaign_service
from app.campaigns.database import CampaignDatabase
from app.campaigns.repository import CampaignConflictError, CampaignRepository
from app.campaigns.service import CampaignService
from app.campaigns.task_manager import CampaignTaskManager


def make_target() -> Target:
    return Target(
        name="IPL Auction",
        target_url="https://example.com",
        objective="Test concurrent bidding and auction recovery.",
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
            "discovery_summary": "Recovered discovery",
        },
        "current_stage": "discovery",
        "error": None,
        "stage_status": {
            **state["stage_status"],
            "discovery": "completed",
        },
    }


def failed_discovery_node(state):
    return {
        "discovery_result": {
            "target_url": "https://example.com",
            "discovery_status": "failed",
            "pages_visited": 0,
        },
        "discovery_status": "failed",
        "application_map": None,
        "current_stage": "discovery",
        "error": "Target temporarily unreachable",
        "stage_status": {
            **state["stage_status"],
            "discovery": "failed",
        },
    }


async def wait_for_status(
    repository: CampaignRepository,
    campaign_id: str,
    expected_status: str,
    timeout: float = 5.0,
) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        campaign = await repository.get(campaign_id)
        if campaign and campaign["status"] == expected_status:
            return campaign
        await asyncio.sleep(0.03)
    raise TimeoutError(
        f"Campaign {campaign_id} did not reach '{expected_status}' within {timeout}s"
    )


# ------------------------------------------------------------------
# A2: Concurrency Protection
# ------------------------------------------------------------------


async def test_atomic_transition_status_prevents_concurrent_claim(tmp_path):
    db_path = str(tmp_path / "a2_atomic.db")
    db = CampaignDatabase(db_path)
    await db.initialize()
    repo = CampaignRepository(db_path)

    await repo.create("camp-atomic", "Atomic Test", make_target().model_dump(mode="json"))

    async def try_claim():
        try:
            return await repo.transition_status(
                campaign_id="camp-atomic",
                expected_statuses=("created",),
                new_status="discovering",
                current_stage="discovery",
            )
        except CampaignConflictError as exc:
            return exc

    results = await asyncio.gather(*(try_claim() for _ in range(10)))

    successes = [r for r in results if isinstance(r, dict)]
    conflicts = [r for r in results if isinstance(r, CampaignConflictError)]

    assert len(successes) == 1
    assert len(conflicts) == 9
    assert successes[0]["status"] == "discovering"


async def test_concurrent_start_discovery_allows_only_one(tmp_path):
    db_path = str(tmp_path / "a2_service.db")
    db = CampaignDatabase(db_path)
    await db.initialize()
    repo = CampaignRepository(db_path)
    task_manager = CampaignTaskManager()

    calls = 0

    async def slow_discovery_node(state):
        nonlocal calls
        calls += 1
        await asyncio.sleep(0.1)
        return successful_discovery_node(state)

    graph = build_kakarot_graph(
        checkpointer=InMemorySaver(),
        discovery_node_fn=slow_discovery_node,
        execution_enabled=False,
    )
    service = CampaignService(
        repository=repo,
        graph=graph,
        task_manager=task_manager,
        campaign_locks={},
    )

    created = await service.create_campaign("Race Campaign", make_target())
    campaign_id = created["id"]

    async def attempt():
        try:
            return await service.start_discovery(campaign_id)
        except CampaignConflictError as exc:
            return exc

    results = await asyncio.gather(*(attempt() for _ in range(5)))

    started = [r for r in results if isinstance(r, dict)]
    conflicts = [r for r in results if isinstance(r, CampaignConflictError)]

    assert len(started) == 1
    assert len(conflicts) == 4

    await wait_for_status(repo, campaign_id, "awaiting_approval")
    assert calls == 1
    await task_manager.shutdown()


async def test_concurrent_approve_allows_only_one(tmp_path):
    db_path = str(tmp_path / "a2_approve.db")
    db = CampaignDatabase(db_path)
    await db.initialize()
    repo = CampaignRepository(db_path)
    task_manager = CampaignTaskManager()

    graph = build_kakarot_graph(
        checkpointer=InMemorySaver(),
        discovery_node_fn=successful_discovery_node,
        execution_enabled=False,
    )
    service = CampaignService(
        repository=repo,
        graph=graph,
        task_manager=task_manager,
        campaign_locks={},
    )

    created = await service.create_campaign("Approve Race", make_target())
    campaign_id = created["id"]
    await service.start_discovery(campaign_id)
    await wait_for_status(repo, campaign_id, "awaiting_approval")

    async def try_approve():
        try:
            return await service.approve_campaign(campaign_id, approved=True)
        except CampaignConflictError as exc:
            return exc

    results = await asyncio.gather(try_approve(), try_approve())

    approved = [r for r in results if isinstance(r, dict)]
    conflicts = [r for r in results if isinstance(r, CampaignConflictError)]

    assert len(approved) == 1
    assert len(conflicts) == 1
    assert approved[0]["campaign"]["status"] == "approved"
    await task_manager.shutdown()


# ------------------------------------------------------------------
# A3: Failure Handling, Timeout, Cancellation & Retry
# ------------------------------------------------------------------


async def test_discovery_failure_and_retry_api(tmp_path):
    db_path = str(tmp_path / "a3_retry.db")
    db = CampaignDatabase(db_path)
    await db.initialize()
    repo = CampaignRepository(db_path)
    task_manager = CampaignTaskManager()
    locks = {}

    should_fail = True

    def flaky_discovery_node(state):
        if should_fail:
            return failed_discovery_node(state)
        return successful_discovery_node(state)

    graph = build_kakarot_graph(
        checkpointer=InMemorySaver(),
        discovery_node_fn=flaky_discovery_node,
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
        created = client.post(
            "/api/v1/campaigns",
            json={"name": "Retry Test", "target": make_target().model_dump(mode="json")},
        )
        campaign_id = created.json()["id"]

        assert client.post(f"/api/v1/campaigns/{campaign_id}/discover").status_code == 202
        failed = await wait_for_status(repo, campaign_id, "discovery_failed")
        assert failed["error"] == "Target temporarily unreachable"
        assert failed["retry_count"] == 0

        # Cannot retry with /discover; must use /retry
        assert client.post(f"/api/v1/campaigns/{campaign_id}/discover").status_code == 409

        should_fail = False
        retry_res = client.post(f"/api/v1/campaigns/{campaign_id}/retry")
        assert retry_res.status_code == 202
        assert retry_res.json()["retry_count"] == 1

        recovered = await wait_for_status(repo, campaign_id, "awaiting_approval")
        assert recovered["retry_count"] == 1
        assert recovered["error"] is None

    await task_manager.shutdown()


async def test_discovery_timeout_marks_discovery_failed(tmp_path):
    db_path = str(tmp_path / "a3_timeout.db")
    db = CampaignDatabase(db_path)
    await db.initialize()
    repo = CampaignRepository(db_path)
    task_manager = CampaignTaskManager()

    async def hanging_discovery_node(state):
        await asyncio.sleep(5)
        return successful_discovery_node(state)

    graph = build_kakarot_graph(
        checkpointer=InMemorySaver(),
        discovery_node_fn=hanging_discovery_node,
        execution_enabled=False,
    )
    service = CampaignService(
        repository=repo,
        graph=graph,
        task_manager=task_manager,
        discovery_timeout_seconds=0.05,
        campaign_locks={},
    )

    created = await service.create_campaign("Timeout Test", make_target())
    await service.start_discovery(created["id"])

    timed_out = await wait_for_status(repo, created["id"], "discovery_failed")
    assert "timed out" in (timed_out["error"] or "").lower()
    await task_manager.shutdown()


async def test_cancel_running_campaign_marks_interrupted_and_can_retry(tmp_path):
    db_path = str(tmp_path / "a3_cancel.db")
    db = CampaignDatabase(db_path)
    await db.initialize()
    repo = CampaignRepository(db_path)
    task_manager = CampaignTaskManager()

    started = asyncio.Event()
    allow_finish = False

    async def controllable_discovery_node(state):
        started.set()
        if not allow_finish:
            await asyncio.sleep(10)
        return successful_discovery_node(state)

    graph = build_kakarot_graph(
        checkpointer=InMemorySaver(),
        discovery_node_fn=controllable_discovery_node,
        execution_enabled=False,
    )
    service = CampaignService(
        repository=repo,
        graph=graph,
        task_manager=task_manager,
        campaign_locks={},
    )

    created = await service.create_campaign("Cancel Test", make_target())
    campaign_id = created["id"]

    await service.start_discovery(campaign_id)
    await started.wait()

    cancel_res = await service.cancel_campaign(campaign_id)
    assert cancel_res["task_cancelled"] is True
    assert cancel_res["campaign"]["status"] == "interrupted"

    allow_finish = True
    retry_res = await service.retry_campaign(campaign_id)
    assert retry_res["retry_count"] == 1

    recovered = await wait_for_status(repo, campaign_id, "awaiting_approval")
    assert recovered["status"] == "awaiting_approval"
    await task_manager.shutdown()


async def test_submit_failure_rolls_back_status(tmp_path):
    db_path = str(tmp_path / "a3_rollback.db")
    db = CampaignDatabase(db_path)
    await db.initialize()
    repo = CampaignRepository(db_path)

    class FailingTaskManager:
        async def submit(self, campaign_id, factory):
            raise RuntimeError("Task queue saturated")

    graph = build_kakarot_graph(
        checkpointer=InMemorySaver(),
        discovery_node_fn=successful_discovery_node,
        execution_enabled=False,
    )
    service = CampaignService(
        repository=repo,
        graph=graph,
        task_manager=FailingTaskManager(),
        campaign_locks={},
    )

    created = await service.create_campaign("Rollback Test", make_target())
    with pytest.raises(RuntimeError, match="saturated"):
        await service.start_discovery(created["id"])

    saved = await repo.get(created["id"])
    assert saved["status"] == "created"
    assert saved["current_stage"] == "created"


# ------------------------------------------------------------------
# A4: Checkpoint Recovery After Server Restart
# ------------------------------------------------------------------


async def test_restart_reconciles_checkpointed_approval_and_resumes(tmp_path):
    db_path = str(tmp_path / "a4_approval_recovery.db")
    db = CampaignDatabase(db_path)
    await db.initialize()

    # Instance 1: creates campaign, checkpoints graph at approval, crashes before DB update.
    repo1 = CampaignRepository(db_path)
    created = await repo1.create(
        "camp-a4-approve",
        "Restart Approval",
        make_target().model_dump(mode="json"),
    )
    campaign_id = created["id"]
    await repo1.update_status(campaign_id, status="discovering", current_stage="discovery")

    async with AsyncSqliteSaver.from_conn_string(db_path) as saver1:
        graph1 = build_kakarot_graph(
            checkpointer=saver1,
            discovery_node_fn=successful_discovery_node,
            execution_enabled=False,
        )
        service1 = CampaignService(repo1, graph1, CampaignTaskManager())
        await graph1.ainvoke(
            service1._build_initial_state(campaign_id, created),
            config=service1._graph_config(campaign_id),
        )

    # Instance 2 (after server restart): reconciles stale "discovering" via checkpoint.
    repo2 = CampaignRepository(db_path)
    task_manager2 = CampaignTaskManager()
    async with AsyncSqliteSaver.from_conn_string(db_path) as saver2:
        graph2 = build_kakarot_graph(
            checkpointer=saver2,
            discovery_node_fn=successful_discovery_node,
            execution_enabled=False,
        )
        service2 = CampaignService(repo2, graph2, task_manager2, campaign_locks={})

        summary = await service2.recover_interrupted_campaigns(auto_resume=False)
        assert summary == [
            {
                "campaign_id": campaign_id,
                "action": "reconciled_to_awaiting_approval",
            }
        ]

        saved = await repo2.get(campaign_id)
        assert saved["status"] == "awaiting_approval"

        # Human approval works seamlessly after restart using the persisted checkpoint.
        approval = await service2.approve_campaign(campaign_id, approved=True)
        assert approval["campaign"]["status"] == "approved"
        assert approval["workflow"]["stage_status"]["approval"] == "approved"

    await task_manager2.shutdown()


async def test_restart_marks_uncheckpointed_discovering_as_interrupted_and_auto_resumes(tmp_path):
    db_path = str(tmp_path / "a4_auto_resume.db")
    db = CampaignDatabase(db_path)
    await db.initialize()

    repo1 = CampaignRepository(db_path)
    await repo1.create(
        "camp-a4-manual",
        "Manual Resume",
        make_target().model_dump(mode="json"),
    )
    await repo1.update_status("camp-a4-manual", status="discovering", current_stage="discovery")

    await repo1.create(
        "camp-a4-auto",
        "Auto Resume",
        make_target().model_dump(mode="json"),
    )
    await repo1.update_status("camp-a4-auto", status="discovering", current_stage="discovery")

    async with AsyncSqliteSaver.from_conn_string(db_path) as saver2:
        graph2 = build_kakarot_graph(
            checkpointer=saver2,
            discovery_node_fn=successful_discovery_node,
            execution_enabled=False,
        )
        repo2 = CampaignRepository(db_path)
        task_manager2 = CampaignTaskManager()
        service2 = CampaignService(repo2, graph2, task_manager2, campaign_locks={})

        # First pass with auto_resume=False marks stale rows interrupted.
        summary_manual = await service2.recover_interrupted_campaigns(auto_resume=False)
        assert {item["campaign_id"]: item["action"] for item in summary_manual} == {
            "camp-a4-manual": "marked_interrupted",
            "camp-a4-auto": "marked_interrupted",
        }
        assert (await repo2.get("camp-a4-manual"))["status"] == "interrupted"

        # Put camp-a4-auto back to stale "discovering" and verify auto_resume=True restarts it.
        await repo2.update_status("camp-a4-auto", status="discovering", current_stage="discovery")
        summary_auto = await service2.recover_interrupted_campaigns(auto_resume=True)
        assert summary_auto == [
            {
                "campaign_id": "camp-a4-auto",
                "action": "resumed_from_checkpoint",
            }
        ]

        resumed = await wait_for_status(repo2, "camp-a4-auto", "awaiting_approval")
        assert resumed["retry_count"] == 1
        await task_manager2.shutdown()


async def test_database_migrates_legacy_table_without_retry_count(tmp_path):
    db_path = str(tmp_path / "legacy.db")

    async with aiosqlite.connect(db_path) as conn:
        await conn.execute(
            """
            CREATE TABLE campaigns (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                target TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'created',
                current_stage TEXT NOT NULL DEFAULT 'created',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                error TEXT
            )
            """
        )
        await conn.commit()

    database = CampaignDatabase(db_path)
    await database.initialize()

    repo = CampaignRepository(db_path)
    created = await repo.create("camp-legacy", "Legacy", {"target_url": "https://example.com"})
    assert created["retry_count"] == 0
