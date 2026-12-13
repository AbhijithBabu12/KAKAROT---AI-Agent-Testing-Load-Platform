from uuid import uuid4

from langgraph.types import Command

from app.agents.schemas.target import Target


class CampaignService:

    def __init__(self, repository, graph):
        self.repository = repository
        self.graph = graph

    async def create_campaign(self, name: str, target: Target):

        campaign_id = str(uuid4())

        campaign = await self.repository.create(
            campaign_id=campaign_id,
            name=name,
            target=target.model_dump(mode="json"),
        )

        return campaign

    async def get_campaign(self, campaign_id: str):

        return await self.repository.get(campaign_id)

    async def list_campaigns(self):

        return await self.repository.list_all()

    async def start_discovery(self, campaign_id: str):

        campaign = await self.repository.get(campaign_id)

        if campaign is None:
            return None

        if campaign["status"] != "created":
            raise ValueError(
                f"Campaign cannot start from status: {campaign['status']}"
            )

        await self.repository.update_status(
            campaign_id,
            status="discovering",
            current_stage="discovery",
        )

        target = Target.model_validate(campaign["target"])

        initial_state = {
            "campaign_id": campaign_id,
            "campaign_name": campaign["name"],
            "target": target.model_dump(mode="json"),

            "discovery_result": None,
            "application_map": None,
            "discovery_status": "pending",

            "scenarios": [],
            "personas": [],

            "approved": False,

            "safety_approved": False,
            "safety_result": None,

            "execution_results": None,
            "validation_results": None,
            "final_report": None,

            "current_stage": "discovery",
            "stage_status": {
                "discovery": "pending",
                "planning": "pending",
                "approval": "pending",
                "safety": "pending",
                "execution": "pending",
                "validation": "pending",
                "analysis": "pending",
            },

            "error": None,
        }

        config = {
            "configurable": {
                "thread_id": campaign_id
            }
        }

        try:

            result = await self.graph.ainvoke(
                initial_state,
                config=config,
            )

            # LangGraph pauses when it reaches interrupt()
            if result.get("__interrupt__"):

                await self.repository.update_status(
                    campaign_id,
                    status="awaiting_approval",
                    current_stage="approval",
                )

            elif result.get("discovery_status") == "failed":

                await self.repository.update_status(
                    campaign_id,
                    status="discovery_failed",
                    current_stage="discovery",
                    error=result.get("error"),
                )

            else:

                await self.repository.update_status(
                    campaign_id,
                    status="completed",
                    current_stage=result.get("current_stage"),
                )

            return {
                "campaign": await self.repository.get(campaign_id),
                "workflow": result,
            }

        except Exception as exc:

            await self.repository.update_status(
                campaign_id,
                status="failed",
                current_stage="discovery",
                error=str(exc),
            )

            raise

    async def approve_campaign(
        self,
        campaign_id: str,
        approved: bool,
        feedback: str | None = None,
    ):

        campaign = await self.repository.get(campaign_id)

        if campaign is None:
            return None

        if campaign["status"] != "awaiting_approval":
            raise ValueError(
                "Campaign is not awaiting approval."
            )

        config = {
            "configurable": {
                "thread_id": campaign_id
            }
        }

        result = await self.graph.ainvoke(
            Command(
                resume={
                    "approved": approved,
                    "feedback": feedback,
                }
            ),
            config=config,
        )

        status = "approved" if approved else "rejected"

        await self.repository.update_status(
            campaign_id,
            status=status,
            current_stage="approval",
        )

        return {
            "campaign": await self.repository.get(campaign_id),
            "workflow": result,
        }