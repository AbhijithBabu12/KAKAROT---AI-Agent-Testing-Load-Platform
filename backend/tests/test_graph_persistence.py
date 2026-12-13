import pytest

from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.types import Command

from app.agents.core.graph import build_kakarot_graph

def successful_discovery_node(state):
    return {
        "discovery_result": {
            "discovery_status": "completed",
            "pages_visited": 1,
        },
        "discovery_status": "completed",
        "application_map": {
            "application_name": "IPL Auction Platform",
            "pages": [],
            "api_endpoints": [],
            "workflows": [],
        },
        "current_stage": "discovery",
        "stage_status": {
            **state["stage_status"],
            "discovery": "completed",
        },
    }


def make_initial_state():

    return {
        "campaign_id": "campaign-persistence-001",
        "campaign_name": "IPL Auction Test",

        "target": {
            "name": "IPL Auction",
            "target_url": "https://example.com",
        },
        
        "discovery_result": None,
        "discovery_status": "pending",
        "application_map": None,
        "scenarios": [],
        "personas": [],

        "approved": False,

        "safety_approved": True,
        "safety_result": None,

        "execution_results": None,
        "validation_results": None,
        "final_report": None,

        "current_stage": "initialized",
        "stage_status": {},

        "error": None,
    }


@pytest.mark.asyncio
async def test_human_approval_and_resume(tmp_path):

    db_path = str(tmp_path / "checkpoints.db")

    async with AsyncSqliteSaver.from_conn_string(db_path) as saver:

        graph = build_kakarot_graph(checkpointer=saver,
                                    discovery_node_fn=successful_discovery_node,
                                    execution_enabled=True,)

        config = {
            "configurable": {
                "thread_id": "campaign-persistence-001"
            }
        }

        result = await graph.ainvoke(
            make_initial_state(),
            config=config,
        )

        # Graph should pause at approval.

        snapshot = await graph.aget_state(config)

        assert snapshot.next == ("approval",)

        assert snapshot.values["current_stage"] == "planning"
        
        # Resume after human approval.
        result = await graph.ainvoke(
            Command(resume={"approved": True}),
            config=config,
        )

        assert result["stage_status"]["approval"] == "approved"
        assert result["current_stage"] == "analysis"


@pytest.mark.asyncio
async def test_rejected_campaign_does_not_execute(tmp_path):

    db_path = str(tmp_path / "rejected.db")

    async with AsyncSqliteSaver.from_conn_string(db_path) as saver:

        graph = build_kakarot_graph(checkpointer=saver,
                                    discovery_node_fn=successful_discovery_node,
                                    execution_enabled=True,)

        config = {
            "configurable": {
                "thread_id": "campaign-rejected-001"
            }
        }

        await graph.ainvoke(
            make_initial_state(),
            config=config,
        )

        result = await graph.ainvoke(
            Command(resume={"approved": False}),
            config=config,
        )

        assert result["stage_status"]["approval"] == "rejected"

        assert "safety" not in result["stage_status"]
        assert "execution" not in result["stage_status"]