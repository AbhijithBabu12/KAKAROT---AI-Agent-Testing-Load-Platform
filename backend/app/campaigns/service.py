import asyncio
import logging
from uuid import uuid4

from langgraph.types import Command

from app.agents.schemas.target import Target
from app.campaigns.repository import CampaignConflictError
from app.campaigns.schemas import TestAccountInput
from app.core.config import settings

logger = logging.getLogger(__name__)

ACTIVE_CAMPAIGN_STATUSES = ("discovering", "approving", "executing")
RETRYABLE_CAMPAIGN_STATUSES = (
    "discovery_failed",
    "planning_failed",
    "execution_failed",
    "failed",
    "interrupted",
)


class CampaignService:

    def __init__(
        self,
        repository,
        graph,
        task_manager,
        discovery_timeout_seconds: float = 300.0,
        campaign_locks: dict[str, asyncio.Lock] | None = None,
        execution_enabled: bool = False,
        max_active_campaigns_per_user: int | None = None,
    ):
        self.repository = repository
        self.graph = graph
        self.task_manager = task_manager
        self.discovery_timeout_seconds = discovery_timeout_seconds
        self.execution_enabled = execution_enabled
        self.max_active_campaigns_per_user = (
            settings.MAX_ACTIVE_CAMPAIGNS_PER_USER
            if max_active_campaigns_per_user is None
            else max_active_campaigns_per_user
        )
        self._campaign_locks = (
            campaign_locks if campaign_locks is not None else {}
        )

    async def _get_owned_campaign(
        self,
        campaign_id: str,
        owner_id: str | None = None,
    ) -> dict | None:
        campaign = await self.repository.get(campaign_id)
        if campaign is None:
            return None
        if owner_id is not None and campaign.get("owner_id") != owner_id:
            return None
        return campaign

    async def _enforce_user_quota(self, owner_id: str | None) -> None:
        if (
            owner_id is None
            or self.max_active_campaigns_per_user <= 0
            or not hasattr(self.repository, "count_active_by_owner")
        ):
            return
        active = await self.repository.count_active_by_owner(
            owner_id,
            ACTIVE_CAMPAIGN_STATUSES,
        )
        if active >= self.max_active_campaigns_per_user:
            raise CampaignConflictError(
                f"Active campaign limit reached ({active}/{self.max_active_campaigns_per_user}). "
                "Wait for an active run to finish or cancel it first."
            )

    def _get_lock(self, campaign_id: str) -> asyncio.Lock:
        lock = self._campaign_locks.get(campaign_id)
        if lock is None:
            lock = asyncio.Lock()
            self._campaign_locks[campaign_id] = lock
        return lock

    @staticmethod
    def _graph_config(campaign_id: str) -> dict:
        return {
            "configurable": {
                "thread_id": campaign_id,
            }
        }

    async def _runtime_graph_config(self, campaign_id: str) -> dict:
        secrets: list[dict] = []
        if hasattr(self.repository, "get_secrets"):
            secrets = await self.repository.get_secrets(campaign_id)
        return {
            "configurable": {
                "thread_id": campaign_id,
                "test_accounts": secrets,
            }
        }

    @staticmethod
    def _build_initial_state(campaign_id: str, campaign: dict) -> dict:
        target = Target.model_validate(campaign["target"])
        return {
            "campaign_id": campaign_id,
            "campaign_name": campaign["name"],
            "target": target.model_dump(mode="json"),
            "discovery_result": None,
            "application_map": None,
            "discovery_status": "pending",
            "scenarios": [],
            "personas": [],
            "workflow_dependencies": [],
            "workload_model": None,
            "planning_result": None,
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

    async def _safe_get_graph_state(self, campaign_id: str):
        try:
            return await self.graph.aget_state(self._graph_config(campaign_id))
        except Exception as exc:
            logger.warning(
                "Could not read graph checkpoint | campaign_id=%s | error=%s",
                campaign_id,
                exc,
            )
            return None

    async def _sync_status_from_graph_result(
        self,
        campaign_id: str,
        result: dict,
    ) -> dict | None:
        if result.get("__interrupt__"):
            return await self.repository.update_status(
                campaign_id,
                status="awaiting_approval",
                current_stage="approval",
                error=None,
            )

        if result.get("discovery_status") == "failed":
            return await self.repository.update_status(
                campaign_id,
                status="discovery_failed",
                current_stage="discovery",
                error=result.get("error"),
            )

        stage_status = result.get("stage_status") or {}
        if stage_status.get("planning") == "failed":
            return await self.repository.update_status(
                campaign_id,
                status="planning_failed",
                current_stage="planning",
                error=result.get("error"),
            )

        if stage_status.get("safety") == "blocked":
            return await self.repository.update_status(
                campaign_id,
                status="safety_blocked",
                current_stage="safety",
                error=result.get("error"),
            )

        if stage_status.get("execution") == "failed":
            return await self.repository.update_status(
                campaign_id,
                status="execution_failed",
                current_stage="execution",
                error=result.get("error"),
            )

        if stage_status.get("approval") == "rejected":
            return await self.repository.update_status(
                campaign_id,
                status="rejected",
                current_stage=result.get("current_stage") or "approval",
                error=None,
            )

        if stage_status.get("execution") in (
            "completed",
            "placeholder_completed",
        ) or stage_status.get("analysis") in (
            "completed",
            "placeholder_completed",
        ):
            return await self.repository.update_status(
                campaign_id,
                status="completed",
                current_stage=result.get("current_stage") or "analysis",
                error=None,
            )

        if stage_status.get("approval") == "approved":
            return await self.repository.update_status(
                campaign_id,
                status="approved",
                current_stage=result.get("current_stage") or "approval",
                error=None,
            )

        return await self.repository.update_status(
            campaign_id,
            status="completed",
            current_stage=result.get("current_stage"),
            error=None,
        )

    async def create_campaign(
        self,
        name: str,
        target: Target,
        test_accounts: list[TestAccountInput] | None = None,
        owner_id: str | None = None,
    ):
        campaign_id = str(uuid4())
        target_payload = target.model_dump(mode="json")

        accounts_payload = [
            acc.model_dump(mode="json")
            for acc in (test_accounts or [])
            if acc.role.strip() and (acc.username or acc.password or acc.token)
        ]
        if accounts_payload:
            refs = dict(target_payload.get("credential_refs") or {})
            for acc in accounts_payload:
                refs.setdefault(acc["role"].strip(), f"vault:{acc['role'].strip()}")
            target_payload["credential_refs"] = refs

        if owner_id is not None:
            created = await self.repository.create(
                campaign_id=campaign_id,
                name=name,
                target=target_payload,
                owner_id=owner_id,
            )
        else:
            created = await self.repository.create(
                campaign_id=campaign_id,
                name=name,
                target=target_payload,
            )
        if accounts_payload and hasattr(self.repository, "save_secrets"):
            await self.repository.save_secrets(campaign_id, accounts_payload)
        return created

    async def get_campaign(
        self,
        campaign_id: str,
        owner_id: str | None = None,
    ):
        return await self._get_owned_campaign(campaign_id, owner_id=owner_id)

    async def delete_campaign(
        self,
        campaign_id: str,
        owner_id: str | None = None,
    ):
        async with self._get_lock(campaign_id):
            campaign = await self._get_owned_campaign(campaign_id, owner_id=owner_id)
            if campaign is None:
                return None
            if campaign["status"] in ACTIVE_CAMPAIGN_STATUSES or self.task_manager.is_running(
                campaign_id
            ):
                raise CampaignConflictError(
                    "Cancel the active campaign and wait for it to stop before deleting it."
                )
            checkpointer = getattr(self.graph, "checkpointer", None)
            delete_thread = getattr(checkpointer, "adelete_thread", None)
            if callable(delete_thread):
                await delete_thread(campaign_id)
            await self.repository.delete(campaign_id)
            self._campaign_locks.pop(campaign_id, None)
            return {"campaign_id": campaign_id, "deleted": True}

    async def get_campaign_plan(
        self,
        campaign_id: str,
        owner_id: str | None = None,
    ):
        """Return campaign metadata plus discovered ApplicationMap and generated test plan."""
        campaign = await self._get_owned_campaign(campaign_id, owner_id=owner_id)
        if campaign is None:
            return None

        snapshot = await self._safe_get_graph_state(campaign_id)
        values = snapshot.values if snapshot and snapshot.values else {}

        return {
            "campaign": campaign,
            "application_map": values.get("application_map"),
            "scenarios": values.get("scenarios", []),
            "personas": values.get("personas", []),
            "workflow_dependencies": values.get("workflow_dependencies", []),
            "workload_model": values.get("workload_model"),
            "planning_result": values.get("planning_result"),
            "stage_status": values.get("stage_status", {}),
        }

    async def get_campaign_results(
        self,
        campaign_id: str,
        owner_id: str | None = None,
    ):
        """Return safety, execution, validation, and analysis state for a campaign."""
        campaign = await self._get_owned_campaign(campaign_id, owner_id=owner_id)
        if campaign is None:
            return None

        snapshot = await self._safe_get_graph_state(campaign_id)
        values = snapshot.values if snapshot and snapshot.values else {}

        return {
            "campaign": campaign,
            "safety_result": values.get("safety_result"),
            "execution_results": values.get("execution_results"),
            "validation_results": values.get("validation_results"),
            "final_report": values.get("final_report"),
            "stage_status": values.get("stage_status", {}),
        }

    async def get_campaign_report(
        self,
        campaign_id: str,
        owner_id: str | None = None,
    ):
        """Return the campaign validation summary and final generated report."""
        campaign = await self._get_owned_campaign(campaign_id, owner_id=owner_id)
        if campaign is None:
            return None

        snapshot = await self._safe_get_graph_state(campaign_id)
        values = snapshot.values if snapshot and snapshot.values else {}

        return {
            "campaign": campaign,
            "report": values.get("final_report"),
            "validation_results": values.get("validation_results"),
            "stage_status": values.get("stage_status", {}),
        }

    async def list_campaigns(self, owner_id: str | None = None):
        if owner_id is not None:
            return await self.repository.list_all(owner_id=owner_id)
        return await self.repository.list_all()

    async def start_discovery(
        self,
        campaign_id: str,
        owner_id: str | None = None,
    ):
        async with self._get_lock(campaign_id):
            existing = await self._get_owned_campaign(campaign_id, owner_id=owner_id)
            if existing is None:
                return None

            await self._enforce_user_quota(owner_id)

            claimed = await self.repository.transition_status(
                campaign_id=campaign_id,
                expected_statuses=("created",),
                new_status="discovering",
                current_stage="discovery",
                error=None,
            )

            if claimed is None:
                return None

            try:
                await self.task_manager.submit(
                    campaign_id,
                    lambda: self._run_discovery(campaign_id),
                )
            except Exception:
                await self.repository.transition_status(
                    campaign_id=campaign_id,
                    expected_statuses=("discovering",),
                    new_status="created",
                    current_stage="created",
                    error=None,
                )
                raise

        return {
            "campaign_id": campaign_id,
            "status": "discovering",
            "message": "Campaign discovery started.",
        }

    async def retry_campaign(
        self,
        campaign_id: str,
        owner_id: str | None = None,
    ):
        """Retry a failed or interrupted campaign from its last safe checkpoint."""
        async with self._get_lock(campaign_id):
            existing = await self._get_owned_campaign(campaign_id, owner_id=owner_id)
            if existing is None:
                return None

            await self._enforce_user_quota(owner_id)

            previous_status = existing["status"]
            previous_stage = existing["current_stage"]
            previous_error = existing.get("error")

            target_status = (
                "executing"
                if previous_status == "execution_failed"
                else "discovering"
            )
            target_stage = (
                "execution"
                if previous_status == "execution_failed"
                else "discovery"
            )

            claimed = await self.repository.transition_status(
                campaign_id=campaign_id,
                expected_statuses=RETRYABLE_CAMPAIGN_STATUSES,
                new_status=target_status,
                current_stage=target_stage,
                error=None,
                increment_retry=True,
            )

            if claimed is None:
                return None

            try:
                await self.task_manager.submit(
                    campaign_id,
                    lambda: self._run_discovery(
                        campaign_id,
                        resume_from_checkpoint=True,
                    ),
                )
            except Exception:
                await self.repository.update_status(
                    campaign_id,
                    status=previous_status,
                    current_stage=previous_stage,
                    error=previous_error,
                )
                raise

        return {
            "campaign_id": campaign_id,
            "status": target_status,
            "retry_count": claimed["retry_count"],
            "message": "Campaign recovery started.",
        }

    async def cancel_campaign(
        self,
        campaign_id: str,
        owner_id: str | None = None,
    ):
        """Cancel an active campaign task or mark an active campaign interrupted."""
        existing = await self._get_owned_campaign(campaign_id, owner_id=owner_id)
        if existing is None:
            return None

        if existing["status"] not in ACTIVE_CAMPAIGN_STATUSES:
            raise CampaignConflictError(
                f"Campaign cannot be cancelled from status: {existing['status']}"
            )

        cancelled_task = await self.task_manager.cancel(campaign_id)
        updated = await self.repository.get(campaign_id)

        if updated and updated["status"] in ACTIVE_CAMPAIGN_STATUSES:
            updated = await self.repository.update_status(
                campaign_id,
                status="interrupted",
                error="Campaign execution cancelled by user.",
            )

        return {
            "campaign": updated,
            "task_cancelled": cancelled_task,
        }

    async def _run_discovery(
        self,
        campaign_id: str,
        resume_from_checkpoint: bool = False,
    ):
        campaign = await self.repository.get(campaign_id)
        if campaign is None:
            return

        config = await self._runtime_graph_config(campaign_id)
        graph_input: dict | None = None

        try:
            if resume_from_checkpoint:
                snapshot = await self._safe_get_graph_state(campaign_id)
                next_nodes = tuple(snapshot.next) if snapshot and snapshot.next else ()

                if "approval" in next_nodes:
                    await self.repository.update_status(
                        campaign_id,
                        status="awaiting_approval",
                        current_stage="approval",
                        error=None,
                    )
                    return

                if snapshot and snapshot.values and next_nodes:
                    graph_input = None
                elif snapshot and snapshot.values and not next_nodes:
                    stage_status = snapshot.values.get("stage_status") or {}
                    if snapshot.values.get("discovery_status") == "failed":
                        graph_input = self._build_initial_state(campaign_id, campaign)
                    elif stage_status.get("planning") == "failed":
                        await self.graph.aupdate_state(
                            config,
                            {
                                "error": None,
                                "stage_status": {
                                    **stage_status,
                                    "planning": "pending",
                                },
                            },
                            as_node="discovery",
                        )
                        graph_input = None
                    elif (
                        stage_status.get("execution") == "failed"
                        and snapshot.values.get("approved")
                    ):
                        await self.graph.aupdate_state(
                            config,
                            {
                                "error": None,
                                "stage_status": {
                                    **stage_status,
                                    "execution": "pending",
                                },
                            },
                            as_node="safety",
                        )
                        graph_input = None
                    else:
                        await self._sync_status_from_graph_result(
                            campaign_id,
                            snapshot.values,
                        )
                        return
                else:
                    graph_input = self._build_initial_state(campaign_id, campaign)
            else:
                graph_input = self._build_initial_state(campaign_id, campaign)

            result = await asyncio.wait_for(
                self.graph.ainvoke(graph_input, config=config),
                timeout=self.discovery_timeout_seconds,
            )

            await self._sync_status_from_graph_result(campaign_id, result)

        except TimeoutError:
            timeout_msg = (
                f"Campaign workflow timed out after "
                f"{self.discovery_timeout_seconds}s"
            )
            logger.error(
                "Campaign workflow timeout | campaign_id=%s",
                campaign_id,
            )
            failed_status = (
                "execution_failed"
                if campaign["status"] == "executing"
                else "discovery_failed"
            )
            await self.repository.update_status(
                campaign_id,
                status=failed_status,
                current_stage=campaign["current_stage"],
                error=timeout_msg,
            )

        except asyncio.CancelledError:
            logger.warning(
                "Campaign execution cancelled | campaign_id=%s",
                campaign_id,
            )
            try:
                await asyncio.shield(
                    self.repository.update_status(
                        campaign_id,
                        status="interrupted",
                        error="Campaign execution was interrupted.",
                    )
                )
            except Exception as db_exc:
                logger.warning(
                    "Failed to persist interrupted status | campaign_id=%s | error=%s",
                    campaign_id,
                    db_exc,
                )
            raise

        except Exception as exc:
            logger.exception(
                "Campaign workflow crashed | campaign_id=%s",
                campaign_id,
            )
            await self.repository.update_status(
                campaign_id,
                status="failed",
                current_stage=campaign["current_stage"],
                error=f"{type(exc).__name__}: {exc}",
            )
            raise

    async def _run_execution(
        self,
        campaign_id: str,
        feedback: str | None = None,
    ) -> None:
        campaign = await self.repository.get(campaign_id)
        if campaign is None:
            return

        target_duration = float(
            (campaign.get("target") or {}).get("max_duration_seconds", 60)
        )
        exec_timeout = max(60.0, target_duration + 60.0)
        config = await self._runtime_graph_config(campaign_id)

        try:
            result = await asyncio.wait_for(
                self.graph.ainvoke(
                    Command(
                        resume={
                            "approved": True,
                            "feedback": feedback,
                        }
                    ),
                    config=config,
                ),
                timeout=exec_timeout,
            )
            await self._sync_status_from_graph_result(campaign_id, result)

        except TimeoutError:
            await self.repository.update_status(
                campaign_id,
                status="execution_failed",
                current_stage="execution",
                error=f"Campaign execution timed out after {exec_timeout}s",
            )

        except asyncio.CancelledError:
            try:
                await asyncio.shield(
                    self.repository.update_status(
                        campaign_id,
                        status="interrupted",
                        current_stage="execution",
                        error="Campaign execution was interrupted.",
                    )
                )
            except Exception as db_exc:
                logger.warning(
                    "Failed to persist interrupted status | campaign_id=%s | error=%s",
                    campaign_id,
                    db_exc,
                )
            raise

        except Exception as exc:
            logger.exception(
                "Campaign execution crashed | campaign_id=%s",
                campaign_id,
            )
            await self.repository.update_status(
                campaign_id,
                status="execution_failed",
                current_stage="execution",
                error=f"{type(exc).__name__}: {exc}",
            )
            raise

    async def approve_campaign(
        self,
        campaign_id: str,
        approved: bool,
        feedback: str | None = None,
        owner_id: str | None = None,
    ):
        async with self._get_lock(campaign_id):
            existing = await self._get_owned_campaign(campaign_id, owner_id=owner_id)
            if existing is None:
                return None

            if approved:
                await self._enforce_user_quota(owner_id)

            if self.execution_enabled and approved:
                claimed = await self.repository.transition_status(
                    campaign_id=campaign_id,
                    expected_statuses=("awaiting_approval",),
                    new_status="executing",
                    current_stage="execution",
                    error=None,
                )
                if claimed is None:
                    return None

                try:
                    if hasattr(self.task_manager, "wait_for_task"):
                        await asyncio.wait_for(
                            self.task_manager.wait_for_task(campaign_id),
                            timeout=2.0,
                        )
                    await self.task_manager.submit(
                        campaign_id,
                        lambda: self._run_execution(
                            campaign_id,
                            feedback=feedback,
                        ),
                    )
                except Exception:
                    await self.repository.transition_status(
                        campaign_id=campaign_id,
                        expected_statuses=("executing",),
                        new_status="awaiting_approval",
                        current_stage="approval",
                        error=None,
                    )
                    raise

                return {
                    "campaign": await self.repository.get(campaign_id),
                    "status": "executing",
                    "message": "Campaign approved and execution started.",
                }

            claimed = await self.repository.transition_status(
                campaign_id=campaign_id,
                expected_statuses=("awaiting_approval",),
                new_status="approving",
                current_stage="approval",
                error=None,
            )

            if claimed is None:
                return None

            config = await self._runtime_graph_config(campaign_id)

            try:
                result = await self.graph.ainvoke(
                    Command(
                        resume={
                            "approved": approved,
                            "feedback": feedback,
                        }
                    ),
                    config=config,
                )
            except asyncio.CancelledError:
                await asyncio.shield(
                    self.repository.update_status(
                        campaign_id,
                        status="interrupted",
                        current_stage="approval",
                        error="Campaign approval was interrupted.",
                    )
                )
                raise
            except Exception as exc:
                snapshot = await self._safe_get_graph_state(campaign_id)
                next_nodes = tuple(snapshot.next) if snapshot and snapshot.next else ()
                if "approval" in next_nodes:
                    await self.repository.update_status(
                        campaign_id,
                        status="awaiting_approval",
                        current_stage="approval",
                        error=f"{type(exc).__name__}: {exc}",
                    )
                else:
                    await self.repository.update_status(
                        campaign_id,
                        status="failed",
                        current_stage="approval",
                        error=f"{type(exc).__name__}: {exc}",
                    )
                raise

            status = "approved" if approved else "rejected"

            await self.repository.update_status(
                campaign_id,
                status=status,
                current_stage="approval",
                error=None,
            )

            return {
                "campaign": await self.repository.get(campaign_id),
                "workflow": result,
            }

    async def recover_interrupted_campaigns(
        self,
        auto_resume: bool = False,
    ) -> list[dict]:
        """
        Reconcile campaigns left in an active status after an unexpected server
        restart using persisted LangGraph checkpoints.
        """
        stale_campaigns = await self.repository.list_by_statuses(
            ACTIVE_CAMPAIGN_STATUSES
        )
        recovered: list[dict] = []

        for campaign in stale_campaigns:
            campaign_id = campaign["id"]

            if self.task_manager.is_running(campaign_id):
                continue

            snapshot = await self._safe_get_graph_state(campaign_id)
            next_nodes = tuple(snapshot.next) if snapshot and snapshot.next else ()

            if "approval" in next_nodes:
                await self.repository.update_status(
                    campaign_id,
                    status="awaiting_approval",
                    current_stage="approval",
                    error=None,
                )
                recovered.append({
                    "campaign_id": campaign_id,
                    "action": "reconciled_to_awaiting_approval",
                })
                continue

            if snapshot and snapshot.values and not next_nodes:
                synced = await self._sync_status_from_graph_result(
                    campaign_id,
                    snapshot.values,
                )
                recovered.append({
                    "campaign_id": campaign_id,
                    "action": f"reconciled_to_{synced['status'] if synced else 'completed'}",
                })
                continue

            await self.repository.update_status(
                campaign_id,
                status="interrupted",
                current_stage=campaign["current_stage"],
                error="Campaign interrupted by server restart.",
            )

            if auto_resume:
                await self.retry_campaign(campaign_id)
                recovered.append({
                    "campaign_id": campaign_id,
                    "action": "resumed_from_checkpoint",
                })
            else:
                recovered.append({
                    "campaign_id": campaign_id,
                    "action": "marked_interrupted",
                })

        if recovered:
            logger.info("Campaign startup recovery summary: %s", recovered)

        return recovered
