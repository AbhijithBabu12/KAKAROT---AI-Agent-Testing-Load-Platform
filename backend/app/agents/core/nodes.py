from app.agents.core.state import KakarotState
from app.agents.discovery.website_explorer import WebsiteExplorer
from app.agents.discovery.application_mapper import ApplicationMapper
from app.agents.schemas.target import Target
from app.agents.schemas.discovery import DiscoveryStatus

from langgraph.types import interrupt


def create_discovery_node(gateway):
    """
    Creates a Discovery node using the shared LLM Gateway.
    """

    async def discovery_node(state: KakarotState) -> dict:
        print("Kakarot: Starting Discovery")

        try:
            # 1. Validate target configuration
            target = Target.model_validate(state["target"])

            # 2. Initialize website explorer
            explorer = WebsiteExplorer(
                allowed_domains=target.allowed_domains,
                max_pages=10,
                max_depth=2,
            )

            # 3. Collect browser and network evidence
            discovery_result = await explorer.discover(
                str(target.target_url)
            )

            discovery_status = discovery_result["discovery_status"]

            if discovery_status == DiscoveryStatus.FAILED.value:
                return {
                    "discovery_result": discovery_result,
                    "discovery_status": discovery_status,
                    "application_map": None,
                    "current_stage": "discovery",
                    "error": "Website discovery failed.",
                    "stage_status": {
                        **state["stage_status"],
                        "discovery": "failed",
                    },
                }

            # 4. Convert collected evidence into ApplicationMap
            mapper = ApplicationMapper(gateway)

            application_map = await mapper.map_application(
                discovery_data=discovery_result,
                application_name=target.name,
            )

            # 5. Save both raw evidence and interpreted map
            return {
                "discovery_result": discovery_result,
                "discovery_status": discovery_status,
                "application_map": application_map.model_dump(mode="json"),
                "current_stage": "discovery",
                "error": None,
                "stage_status": {
                    **state["stage_status"],
                    "discovery": (
                        "completed"
                        if discovery_status == DiscoveryStatus.COMPLETED.value
                        else "partial"
                    ),
                },
            }

        except Exception as exc:
            print(f"Kakarot Discovery Error: {exc}")

            return {
                "discovery_status": DiscoveryStatus.FAILED.value,
                "application_map": None,
                "current_stage": "discovery",
                "error": f"{type(exc).__name__}: {exc}",
                "stage_status": {
                    **state["stage_status"],
                    "discovery": "failed",
                },
            }

    return discovery_node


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
    