import pytest

from langgraph.checkpoint.memory import InMemorySaver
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
        "campaign_id": "campaign-001",
        "campaign_name": "IPL Auction Load Test",

        "target": {
            "name": "IPL Auction Platform",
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


def test_complete_graph_execution():

    graph = build_kakarot_graph(
        checkpointer=InMemorySaver(),
         discovery_node_fn=successful_discovery_node,
         execution_enabled=True,
    )

    config = {
        "configurable": {
            "thread_id": "campaign-001"
        }
    }

    graph.invoke(make_initial_state(), config=config)

    result = graph.invoke(
        Command(resume={"approved": True}),
        config=config,
    )

    assert result["current_stage"] == "analysis"

    assert result["stage_status"]["discovery"] == "completed"
    assert result["stage_status"]["planning"] == "completed"
    assert result["stage_status"]["approval"] == "approved"
    assert result["stage_status"]["safety"] == "approved"


def test_unapproved_campaign_stops_before_execution():

    graph = build_kakarot_graph(
        checkpointer=InMemorySaver(),
         discovery_node_fn=successful_discovery_node,
         execution_enabled=True,
    )

    config = {
        "configurable": {
            "thread_id": "campaign-002"
        }
    }

    graph.invoke(make_initial_state(), config=config)

    result = graph.invoke(
        Command(resume={"approved": False}),
        config=config,
    )

    assert result["stage_status"]["approval"] == "rejected"

    assert "safety" not in result["stage_status"]
    assert "execution" not in result["stage_status"]


def test_safety_gate_blocks_execution():

    state = make_initial_state()
    state["safety_approved"] = False

    graph = build_kakarot_graph(
        checkpointer=InMemorySaver(),
         discovery_node_fn=successful_discovery_node,
         execution_enabled=True,
    )

    config = {
        "configurable": {
            "thread_id": "campaign-003"
        }
    }

    graph.invoke(state, config=config)

    result = graph.invoke(
        Command(resume={"approved": True}),
        config=config,
    )

    assert result["stage_status"]["approval"] == "approved"
    assert result["stage_status"]["safety"] == "blocked"

    assert "execution" not in result["stage_status"]
    
    
def test_safe_mode_stops_after_approval():

    graph = build_kakarot_graph(
        checkpointer=InMemorySaver(),
        discovery_node_fn=successful_discovery_node,
        execution_enabled=False,
    )

    config = {
        "configurable": {
            "thread_id": "campaign-safe-mode-001"
        }
    }

    graph.invoke(
        make_initial_state(),
        config=config,
    )

    result = graph.invoke(
        Command(resume={"approved": True}),
        config=config,
    )

    assert result["stage_status"]["approval"] == "approved"

    assert result["current_stage"] == "approval"

    assert "safety" not in result["stage_status"] or (
        result["stage_status"]["safety"] == "pending"
    )
    
    assert result["stage_status"].get("execution", "pending") == "pending"
    assert result["stage_status"].get("validation", "pending") == "pending"
    assert result["stage_status"].get("analysis", "pending") == "pending"