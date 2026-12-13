from app.agents.core.graph import build_kakarot_graph


def failed_discovery_node(state):
    return {
        "discovery_result": None,
        "discovery_status": "failed",
        "application_map": None,
        "current_stage": "discovery",
        "error": "Website discovery failed.",
        "stage_status": {
            **state["stage_status"],
            "discovery": "failed",
        },
    }


def test_failed_discovery_stops_campaign():

    graph = build_kakarot_graph(
        discovery_node_fn=failed_discovery_node
    )

    state = {
        "campaign_id": "discovery-failure-001",
        "campaign_name": "Discovery Failure Test",
        "target": {},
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

    result = graph.invoke(state)

    assert result["discovery_status"] == "failed"
    assert result["stage_status"]["discovery"] == "failed"

    assert "planning" not in result["stage_status"]
    assert "approval" not in result["stage_status"]
    assert "execution" not in result["stage_status"]