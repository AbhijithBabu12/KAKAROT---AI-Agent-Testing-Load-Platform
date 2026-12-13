import pytest

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from app.agents.core.graph import build_kakarot_graph


def make_initial_state():

    return {
        "campaign_id": "campaign-001",
        "campaign_name": "IPL Auction Load Test",

        "target": {
            "name": "IPL Auction Platform",
            "target_url": "https://example.com",
        },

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
        checkpointer=InMemorySaver()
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
        checkpointer=InMemorySaver()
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
        checkpointer=InMemorySaver()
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