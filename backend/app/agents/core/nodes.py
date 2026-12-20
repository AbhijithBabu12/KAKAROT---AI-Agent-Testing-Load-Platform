import logging

from langchain_core.runnables import RunnableConfig
from langgraph.types import interrupt

from app.agents.core.state import KakarotState
from app.agents.discovery.application_mapper import ApplicationMapper
from app.agents.discovery.browser_manager import run_browser_coroutine
from app.agents.discovery.postman_parser import parse_postman_collection
from app.agents.discovery.website_explorer import WebsiteExplorer
from app.agents.planning.engine import PlanningEngine
from app.agents.safety import evaluate_campaign_safety, is_url_in_allowed_domains
from app.agents.schemas.discovery import DiscoveryStatus
from app.agents.schemas.target import Target
from app.analysis.reporter import ReportGenerator
from app.analysis.validator import DeterministicValidator
from app.execution.coordinator import ExecutionCoordinator
from app.execution.credentials import CredentialResolver

logger = logging.getLogger(__name__)


def create_discovery_node(gateway):
    """Creates a Discovery node using the shared LLM Gateway."""

    async def discovery_node(
        state: KakarotState,
        config: RunnableConfig | None = None,
    ) -> dict:
        logger.info("Kakarot: Starting Discovery")

        try:
            target = Target.model_validate(state["target"])
            test_accounts = ((config or {}).get("configurable") or {}).get(
                "test_accounts", []
            )
            resolved_creds = CredentialResolver.resolve(
                target.credential_refs,
                test_accounts=test_accounts,
            )
            login_cred = next(
                (
                    cred
                    for cred in resolved_creds.values()
                    if cred.username or cred.password
                ),
                None,
            )

            explorer = WebsiteExplorer(
                allowed_domains=target.allowed_domains,
                max_pages=10,
                max_depth=2,
            )

            discovery_result = await run_browser_coroutine(
                lambda: explorer.discover(
                    str(target.target_url),
                    login_credential=login_cred,
                )
            )

            if target.postman_collection:
                postman_reqs = parse_postman_collection(
                    target.postman_collection,
                    str(target.target_url),
                )
                existing_reqs = discovery_result.setdefault("network_requests", [])
                seen = {
                    (r.get("method", "GET").upper(), r.get("url", ""))
                    for r in existing_reqs
                }
                for item in postman_reqs:
                    if not is_url_in_allowed_domains(
                        item["url"],
                        target.allowed_domains,
                    ):
                        continue
                    key = (item["method"], item["url"])
                    if key not in seen:
                        seen.add(key)
                        existing_reqs.append(
                            {
                                "url": item["url"],
                                "method": item["method"],
                                "resource_type": "fetch",
                            }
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

            # Exclude third-party background requests/WebSockets (e.g. analytics,
            # external BaaS sockets) outside Target.allowed_domains so they do not
            # trip the Safety Gate or pollute the ApplicationMap.
            raw_reqs = discovery_result.get("network_requests") or []
            in_scope_reqs = [
                req
                for req in raw_reqs
                if is_url_in_allowed_domains(
                    str(req.get("url") or ""),
                    target.allowed_domains,
                    allow_ws=False,
                )
            ]
            raw_ws = discovery_result.get("websocket_connections") or []
            in_scope_ws = [
                ws
                for ws in raw_ws
                if is_url_in_allowed_domains(
                    str(ws.get("url") or ""),
                    target.allowed_domains,
                    allow_ws=True,
                )
            ]
            if len(raw_ws) != len(in_scope_ws) or len(raw_reqs) != len(in_scope_reqs):
                logger.info(
                    "Filtered out-of-scope discovery traffic | skipped_requests=%d | skipped_ws=%d",
                    len(raw_reqs) - len(in_scope_reqs),
                    len(raw_ws) - len(in_scope_ws),
                )
            discovery_result["network_requests"] = in_scope_reqs
            discovery_result["websocket_connections"] = in_scope_ws

            mapper = ApplicationMapper(gateway)

            application_map = await mapper.map_application(
                discovery_data=discovery_result,
                application_name=target.name,
            )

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
            logger.exception("Kakarot Discovery Error: %s", exc)
            status_code = getattr(exc, "status_code", None)
            error_message = f"{type(exc).__name__}: {exc}"
            if status_code is not None:
                error_message += f" (HTTP {status_code})"

            return {
                "discovery_status": DiscoveryStatus.FAILED.value,
                "application_map": None,
                "current_stage": "discovery",
                "error": error_message,
                "stage_status": {
                    **state["stage_status"],
                    "discovery": "failed",
                },
            }

    return discovery_node


def create_planning_node(gateway):
    """Creates a Scenario & Persona Planning node using the shared LLM Gateway."""

    async def planning_node_async(state: KakarotState) -> dict:
        logger.info("Kakarot: Starting Planning")

        try:
            application_map = state.get("application_map")
            if not application_map:
                return {
                    "scenarios": [],
                    "personas": [],
                    "workflow_dependencies": [],
                    "workload_model": None,
                    "planning_result": None,
                    "current_stage": "planning",
                    "error": "Cannot plan scenarios without an ApplicationMap.",
                    "stage_status": {
                        **state["stage_status"],
                        "planning": "failed",
                    },
                }

            engine = PlanningEngine(gateway)
            plan = await engine.plan(
                application_map=application_map,
                target=state["target"],
            )

            return {
                "scenarios": [s.model_dump(mode="json") for s in plan.scenarios],
                "personas": [p.model_dump(mode="json") for p in plan.personas],
                "workflow_dependencies": [
                    w.model_dump(mode="json")
                    for w in plan.workflow_dependencies
                ],
                "workload_model": plan.workload_model.model_dump(mode="json"),
                "planning_result": plan.model_dump(mode="json"),
                "current_stage": "planning",
                "error": None,
                "stage_status": {
                    **state["stage_status"],
                    "planning": "completed",
                },
            }

        except Exception as exc:
            logger.exception("Kakarot Planning Error: %s", exc)
            return {
                "scenarios": [],
                "personas": [],
                "workflow_dependencies": [],
                "workload_model": None,
                "planning_result": None,
                "current_stage": "planning",
                "error": f"{type(exc).__name__}: {exc}",
                "stage_status": {
                    **state["stage_status"],
                    "planning": "failed",
                },
            }

    return planning_node_async


def create_safety_node():
    """Creates a deterministic pre-execution Safety Gate node."""

    def safety_node_real(state: KakarotState) -> dict:
        logger.info("Kakarot: Evaluating Safety Gate")

        result = evaluate_campaign_safety(
            target_data=state["target"],
            scenarios_data=state.get("scenarios"),
            workload_data=state.get("workload_model"),
            application_map_data=state.get("application_map"),
        )

        return {
            "safety_approved": result.approved,
            "safety_result": result.model_dump(mode="json"),
            "current_stage": "safety",
            "error": "; ".join(result.violations) if not result.approved else None,
            "stage_status": {
                **state["stage_status"],
                "safety": "approved" if result.approved else "blocked",
            },
        }

    return safety_node_real


def create_execution_node(coordinator: ExecutionCoordinator | None = None):
    """Creates an Execution node backed by Playwright, HTTPX, and WebSocket workers."""

    active_coordinator = coordinator or ExecutionCoordinator()

    async def execution_node_async(
        state: KakarotState,
        config: RunnableConfig | None = None,
    ) -> dict:
        logger.info("Kakarot: Starting Execution Engine")

        try:
            test_accounts = ((config or {}).get("configurable") or {}).get(
                "test_accounts", []
            )
            summary = await active_coordinator.execute(
                target=state["target"],
                scenarios=state.get("scenarios", []),
                workload=state.get("workload_model"),
                application_map=state.get("application_map"),
                personas=state.get("personas", []),
                test_accounts=test_accounts,
            )

            return {
                "execution_results": summary.model_dump(mode="json"),
                "current_stage": "execution",
                "error": None,
                "stage_status": {
                    **state["stage_status"],
                    "execution": "completed",
                },
            }

        except Exception as exc:
            logger.exception("Kakarot Execution Error: %s", exc)
            return {
                "execution_results": None,
                "current_stage": "execution",
                "error": f"{type(exc).__name__}: {exc}",
                "stage_status": {
                    **state["stage_status"],
                    "execution": "failed",
                },
            }

    return execution_node_async


def create_validation_node(validator: DeterministicValidator | None = None):
    """Creates a deterministic Validation node evaluating execution telemetry."""

    active_validator = validator or DeterministicValidator()

    def validation_node_real(state: KakarotState) -> dict:
        logger.info("Kakarot: Running Deterministic Validation")

        execution_results = state.get("execution_results")
        if not execution_results:
            return {
                "validation_results": None,
                "current_stage": "validation",
                "error": "Cannot validate without execution_results.",
                "stage_status": {
                    **state["stage_status"],
                    "validation": "failed",
                },
            }

        summary = active_validator.validate(
            execution_summary=execution_results,
            scenarios=state.get("scenarios", []),
            application_map=state.get("application_map"),
        )

        return {
            "validation_results": summary.model_dump(mode="json"),
            "current_stage": "validation",
            "error": None,
            "stage_status": {
                **state["stage_status"],
                "validation": "completed",
            },
        }

    return validation_node_real


def create_analysis_node(gateway):
    """Creates an Analysis & Report Generation node using the shared LLM Gateway."""

    async def analysis_node_async(state: KakarotState) -> dict:
        logger.info("Kakarot: Generating Final Campaign Report")

        execution_results = state.get("execution_results")
        validation_results = state.get("validation_results")
        if not execution_results or not validation_results:
            return {
                "final_report": None,
                "current_stage": "analysis",
                "error": "Cannot generate report without execution and validation results.",
                "stage_status": {
                    **state["stage_status"],
                    "analysis": "failed",
                },
            }

        app_name = (
            (state.get("application_map") or {}).get("application_name")
            or (state.get("target") or {}).get("name")
            or state["campaign_name"]
        )

        reporter = ReportGenerator(gateway)
        report = await reporter.generate(
            campaign_id=state["campaign_id"],
            campaign_name=state["campaign_name"],
            application_name=app_name,
            target=state["target"],
            execution_summary=execution_results,
            validation_summary=validation_results,
        )

        return {
            "final_report": report.model_dump(mode="json"),
            "current_stage": "analysis",
            "error": None,
            "stage_status": {
                **state["stage_status"],
                "analysis": "completed",
            },
        }

    return analysis_node_async


def planning_node(state: KakarotState) -> dict:
    """Lightweight fallback planning node used when no LLM gateway is supplied."""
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
        "workflow_dependencies": state.get("workflow_dependencies", []),
        "workload_model": state.get("workload_model"),
        "message": "Review and approve this testing campaign.",
    })

    is_approved = approval.get("approved", False)

    return {
        "approved": is_approved,
        "current_stage": "approval",
        "stage_status": {
            **state["stage_status"],
            "approval": "approved" if is_approved else "rejected",
        },
    }


def safety_node(state: KakarotState) -> dict:
    """Fallback safety node used in isolated graph topology tests."""
    return {
        "current_stage": "safety",
        "safety_result": {
            "approved": state["safety_approved"],
        },
        "stage_status": {
            **state["stage_status"],
            "safety": "approved" if state["safety_approved"] else "blocked",
        },
    }


def execution_node(state: KakarotState) -> dict:
    """Fallback execution node used in isolated graph topology tests."""
    return {
        "current_stage": "execution",
        "stage_status": {
            **state["stage_status"],
            "execution": "placeholder_completed",
        },
    }


def validation_node(state: KakarotState) -> dict:
    return {
        "current_stage": "validation",
        "stage_status": {
            **state["stage_status"],
            "validation": "placeholder_completed",
        },
    }


def analysis_node(state: KakarotState) -> dict:
    return {
        "current_stage": "analysis",
        "stage_status": {
            **state["stage_status"],
            "analysis": "placeholder_completed",
        },
    }
