from app.agents.core.state import KakarotState
from langgraph.types import interrupt

def discovery_node(state: KakarotState) -> dict:
    print("Kakarot: Starting Discovery")

    return {
        "current_stage": "discovery",
        "stage_status": {
            **state["stage_status"],
            "discovery": "completed",
        },
    }


def planning_node(state: KakarotState) -> dict:
    print("Kakarot: Starting Planning")

    return {
        "current_stage": "planning",
        "stage_status": {
            **state["stage_status"],
            "planning": "completed",
        },
    }

def approval_node(state: KakarotState) -> dict:

    approval = interrupt({
        "type": "campaign_approval_required",
        "campaign_id": state["campaign_id"],
        "campaign_name": state["campaign_name"],
        "scenarios": state["scenarios"],
        "personas": state["personas"],
        "message": "Review and approve this testing campaign."
    })

    is_approved = approval.get("approved", False)

    return {
        "approved": is_approved,
        "current_stage": "approval",
        "stage_status": {
            **state["stage_status"],
            "approval": (
                "approved" if is_approved else "rejected"
            ),
        },
    }


def safety_node(state: KakarotState) -> dict:
    print("Kakarot: Running Safety Gate")

    return {
        "current_stage": "safety",
        "safety_result": {
            "approved": state["safety_approved"],
        },
        "stage_status": {
            **state["stage_status"],
            "safety": (
                "approved" if state["safety_approved"] else "blocked"
            ),
        },
    }


def execution_node(state: KakarotState) -> dict:
    print("Kakarot: Execution Engine Placeholder")

    return {
        "current_stage": "execution",
        "stage_status": {
            **state["stage_status"],
            "execution": "placeholder_completed",
        },
    }


def validation_node(state: KakarotState) -> dict:
    print("Kakarot: Validation Placeholder")

    return {
        "current_stage": "validation",
        "stage_status": {
            **state["stage_status"],
            "validation": "placeholder_completed",
        },
    }


def analysis_node(state: KakarotState) -> dict:
    print("Kakarot: Analysis Placeholder")

    return {
        "current_stage": "analysis",
        "stage_status": {
            **state["stage_status"],
            "analysis": "placeholder_completed",
        },
    }
    