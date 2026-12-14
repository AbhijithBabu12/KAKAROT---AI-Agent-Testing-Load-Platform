import heapq
import json
import re
from urllib.parse import urlparse

from app.agents.planning.prompts import SCENARIO_PLANNING_SYSTEM_PROMPT
from app.agents.schemas.application import ApplicationMap
from app.agents.schemas.personas import Persona
from app.agents.schemas.planning import (
    LLMPlanningDraft,
    PersonaWorkloadAllocation,
    PlanningResult,
    WorkflowDependency,
    WorkloadModel,
)
from app.agents.schemas.scenarios import (
    Scenario,
    ScenarioAction,
    ScenarioPriority,
)
from app.agents.schemas.target import Target
from app.schemas.llm import LLMMessage, LLMRequest

_PRIORITY_RANK = {
    ScenarioPriority.CRITICAL: 0,
    ScenarioPriority.HIGH: 1,
    ScenarioPriority.MEDIUM: 2,
    ScenarioPriority.LOW: 3,
}


class PlanningEngine:
    """
    Converts a discovered ApplicationMap and Target into a validated,
    evidence-grounded PlanningResult (scenarios, personas, dependencies,
    and bounded workload model).
    """

    def __init__(self, gateway):
        self.gateway = gateway

    async def plan(
        self,
        application_map: ApplicationMap | dict,
        target: Target | dict,
    ) -> PlanningResult:
        app_map = (
            application_map
            if isinstance(application_map, ApplicationMap)
            else ApplicationMap.model_validate(application_map)
        )
        validated_target = (
            target
            if isinstance(target, Target)
            else Target.model_validate(target)
        )

        planning_context = {
            "target": {
                "name": validated_target.name,
                "target_url": str(validated_target.target_url),
                "environment": validated_target.environment.value,
                "objective": validated_target.objective,
                "available_credential_roles": list(
                    validated_target.credential_refs.keys()
                ),
                "limits": {
                    "max_virtual_users": validated_target.max_virtual_users,
                    "max_requests_per_second": (
                        validated_target.max_requests_per_second
                    ),
                    "max_duration_seconds": validated_target.max_duration_seconds,
                },
            },
            "application_map": app_map.model_dump(mode="json"),
        }

        request = LLMRequest(
            messages=[
                LLMMessage(
                    role="system",
                    content=SCENARIO_PLANNING_SYSTEM_PROMPT,
                ),
                LLMMessage(
                    role="user",
                    content=(
                        "Generate a grounded test plan from this Target and "
                        "ApplicationMap:\n\n"
                        f"{json.dumps(planning_context, indent=2)}"
                    ),
                ),
            ],
            temperature=0.2,
            max_tokens=4096,
            response_format="json_object",
        )

        result = await self.gateway.generate_structured(
            request=request,
            output_schema=LLMPlanningDraft,
        )

        return self._validate_and_ground_plan(
            draft=result.data,
            app_map=app_map,
            target=validated_target,
        )

    def _validate_and_ground_plan(
        self,
        draft: LLMPlanningDraft,
        app_map: ApplicationMap,
        target: Target,
    ) -> PlanningResult:
        evidence_index = self._build_evidence_index(app_map)
        observed_selectors = {
            match.group(1).strip()
            for page in app_map.pages
            for element in page.elements
            for match in re.finditer(r"selector=([^,]+)", element)
        }

        # ---------------------------------------------
        # 1. Ground scenarios against ApplicationMap
        # ---------------------------------------------
        grounded_scenarios: list[Scenario] = []
        rejected_scenarios: list[str] = []

        for scenario in draft.scenarios:
            invalid_action = next(
                (
                    step
                    for step in scenario.steps
                    if (
                        step.operation != ScenarioAction.NAVIGATE
                        and not step.selector
                    )
                    or (
                        step.selector is not None
                        and step.selector not in observed_selectors
                    )
                ),
                None,
            )
            if invalid_action is not None:
                rejected_scenarios.append(
                    f"{scenario.name}: rejected due to missing or unobserved UI selector"
                )
                continue

            valid_evidence = [
                item.strip()
                for item in scenario.source_evidence
                if self._is_valid_evidence(item, evidence_index)
            ]

            valid_pages = [
                page
                for page in scenario.target_pages
                if self._normalize_url_or_path(page) in evidence_index["pages"]
            ]

            valid_endpoints = [
                ep
                for ep in scenario.target_endpoints
                if self._normalize_endpoint(ep) in evidence_index["endpoints"]
            ]

            valid_workflow = (
                scenario.target_workflow
                if scenario.target_workflow in evidence_index["workflows"]
                else None
            )

            if not valid_evidence:
                rejected_scenarios.append(
                    f"{scenario.name}: rejected due to missing ApplicationMap evidence"
                )
                continue

            grounded_scenarios.append(
                scenario.model_copy(
                    update={
                        "source_evidence": list(dict.fromkeys(valid_evidence)),
                        "target_pages": list(dict.fromkeys(valid_pages)),
                        "target_endpoints": list(dict.fromkeys(valid_endpoints)),
                        "target_workflow": valid_workflow,
                    }
                )
            )

        # ---------------------------------------------
        # 2. Validate & topologically order scenarios
        # ---------------------------------------------
        surviving_names = {s.name for s in grounded_scenarios}
        valid_dep_targets = surviving_names | evidence_index["workflows"]

        cleaned_scenarios = [
            s.model_copy(
                update={
                    "depends_on": [
                        dep
                        for dep in dict.fromkeys(s.depends_on)
                        if dep in valid_dep_targets and dep != s.name
                    ]
                }
            )
            for s in grounded_scenarios
        ]

        ordered_scenarios = self._order_scenarios(cleaned_scenarios)

        # ---------------------------------------------
        # 3. Validate workflow dependencies
        # ---------------------------------------------
        valid_workflow_names = evidence_index["workflows"] | surviving_names
        validated_dependencies = self._validate_workflow_dependencies(
            dependencies=draft.workflow_dependencies,
            valid_names=valid_workflow_names,
        )

        # ---------------------------------------------
        # 4. Validate personas & build WorkloadModel
        # ---------------------------------------------
        validated_personas, workload_model = self._build_personas_and_workload(
            draft_personas=draft.personas,
            scenarios=ordered_scenarios,
            target=target,
        )

        valid_persona_names = {p.name for p in validated_personas}
        final_scenarios = [
            s.model_copy(
                update={
                    "required_persona": (
                        s.required_persona
                        if s.required_persona in valid_persona_names
                        else None
                    )
                }
            )
            for s in ordered_scenarios
        ]

        return PlanningResult(
            application_name=app_map.application_name,
            scenarios=final_scenarios,
            personas=validated_personas,
            workflow_dependencies=validated_dependencies,
            workload_model=workload_model,
            rejected_scenarios=rejected_scenarios,
            planning_summary=draft.planning_summary,
        )

    @staticmethod
    def _normalize_url_or_path(value: str) -> str:
        raw = value.strip()
        if raw.startswith("page:"):
            raw = raw[5:].strip()
        parsed = urlparse(raw)
        if parsed.scheme and parsed.netloc:
            path = parsed.path or "/"
            return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}{path.rstrip('/') or '/'}"
        return raw.rstrip("/") or "/"

    @staticmethod
    def _normalize_endpoint(value: str) -> str:
        raw = value.strip()
        if raw.startswith("endpoint:"):
            raw = raw[9:].strip()
        parts = raw.split(None, 1)
        if len(parts) == 2 and parts[0].upper() in {
            "GET",
            "POST",
            "PUT",
            "PATCH",
            "DELETE",
            "HEAD",
            "OPTIONS",
        }:
            method = parts[0].upper()
            path = urlparse(parts[1]).path or "/"
            return f"{method} {path}"
        parsed = urlparse(raw)
        return parsed.path or raw

    def _build_evidence_index(self, app_map: ApplicationMap) -> dict[str, set[str] | bool]:
        pages: set[str] = set()
        for page in app_map.pages:
            raw_url = str(page.url)
            pages.add(raw_url)
            pages.add(self._normalize_url_or_path(raw_url))
            parsed_path = urlparse(raw_url).path or "/"
            pages.add(parsed_path)
            pages.add(parsed_path.rstrip("/") or "/")

        endpoints: set[str] = set()
        for ep in app_map.api_endpoints:
            path = urlparse(ep.path).path or "/"
            endpoints.add(path)
            endpoints.add(f"{ep.method.upper()} {path}")

        websockets = {ws.url.strip() for ws in app_map.websocket_connections}
        workflows = {wf.name.strip() for wf in app_map.workflows}

        auth_sources: set[str] = set()
        if app_map.authentication is not None:
            auth_sources.add("authentication")
            if app_map.authentication.login_url:
                login_url = str(app_map.authentication.login_url)
                auth_sources.add(login_url)
                auth_sources.add(self._normalize_url_or_path(login_url))

        return {
            "pages": pages,
            "endpoints": endpoints,
            "websockets": websockets,
            "workflows": workflows,
            "auth": auth_sources,
        }

    def _is_valid_evidence(
        self,
        evidence_item: str,
        evidence_index: dict[str, set[str]],
    ) -> bool:
        raw = evidence_item.strip()
        if not raw:
            return False

        if raw.startswith("workflow:"):
            return raw[9:].strip() in evidence_index["workflows"]
        if raw.startswith("websocket:"):
            return raw[10:].strip() in evidence_index["websockets"]
        if raw.startswith("page:"):
            return (
                raw[5:].strip() in evidence_index["pages"]
                or self._normalize_url_or_path(raw) in evidence_index["pages"]
            )
        if raw.startswith("endpoint:"):
            return self._normalize_endpoint(raw) in evidence_index["endpoints"]

        return (
            raw in evidence_index["pages"]
            or self._normalize_url_or_path(raw) in evidence_index["pages"]
            or self._normalize_endpoint(raw) in evidence_index["endpoints"]
            or raw in evidence_index["websockets"]
            or raw in evidence_index["workflows"]
            or raw.lower() in evidence_index["auth"]
            or raw in evidence_index["auth"]
        )

    @staticmethod
    def _order_scenarios(scenarios: list[Scenario]) -> list[Scenario]:
        if not scenarios:
            return []

        by_name = {s.name: s for s in scenarios}
        index_order = {s.name: idx for idx, s in enumerate(scenarios)}
        in_degree = {s.name: 0 for s in scenarios}
        dependents: dict[str, list[str]] = {s.name: [] for s in scenarios}

        for scenario in scenarios:
            for dep in scenario.depends_on:
                if dep in by_name:
                    in_degree[scenario.name] += 1
                    dependents[dep].append(scenario.name)

        heap: list[tuple[int, int, str]] = []
        for name, degree in in_degree.items():
            if degree == 0:
                rank = _PRIORITY_RANK[by_name[name].priority]
                heapq.heappush(heap, (rank, index_order[name], name))

        ordered: list[Scenario] = []
        visited: set[str] = set()

        while heap:
            _, _, current = heapq.heappop(heap)
            if current in visited:
                continue
            visited.add(current)
            ordered.append(by_name[current])

            for nxt in dependents[current]:
                in_degree[nxt] -= 1
                if in_degree[nxt] == 0:
                    rank = _PRIORITY_RANK[by_name[nxt].priority]
                    heapq.heappush(heap, (rank, index_order[nxt], nxt))

        # Break any remaining cycle deterministically by priority + original order.
        if len(ordered) < len(scenarios):
            remaining = sorted(
                (s for s in scenarios if s.name not in visited),
                key=lambda s: (_PRIORITY_RANK[s.priority], index_order[s.name]),
            )
            ordered.extend(remaining)

        return ordered

    @staticmethod
    def _validate_workflow_dependencies(
        dependencies: list[WorkflowDependency],
        valid_names: set[str],
    ) -> list[WorkflowDependency]:
        cleaned: list[WorkflowDependency] = []
        seen: set[str] = set()

        for dep in dependencies:
            if dep.workflow_name not in valid_names or dep.workflow_name in seen:
                continue
            seen.add(dep.workflow_name)
            filtered_parents = [
                parent
                for parent in dict.fromkeys(dep.depends_on)
                if parent in valid_names and parent != dep.workflow_name
            ]
            cleaned.append(
                dep.model_copy(update={"depends_on": filtered_parents})
            )

        # Assign topological execution_order 1..N
        in_degree = {d.workflow_name: 0 for d in cleaned}
        dependents: dict[str, list[str]] = {d.workflow_name: [] for d in cleaned}
        dep_map = {d.workflow_name: d for d in cleaned}

        for d in cleaned:
            for parent in d.depends_on:
                if parent in dep_map:
                    in_degree[d.workflow_name] += 1
                    dependents[parent].append(d.workflow_name)

        queue = [name for name, deg in in_degree.items() if deg == 0]
        ordered_names: list[str] = []

        while queue:
            current = queue.pop(0)
            ordered_names.append(current)
            for nxt in dependents[current]:
                in_degree[nxt] -= 1
                if in_degree[nxt] == 0:
                    queue.append(nxt)

        for d in cleaned:
            if d.workflow_name not in ordered_names:
                ordered_names.append(d.workflow_name)

        return [
            dep_map[name].model_copy(update={"execution_order": idx + 1})
            for idx, name in enumerate(ordered_names)
        ]

    @staticmethod
    def _estimate_think_time_ms(persona: Persona) -> int:
        desc = f"{persona.name} {persona.behavior_description}".lower()
        if any(word in desc for word in ("aggressive", "stress", "rapid", "burst")):
            return 300
        if any(word in desc for word in ("inactive", "idle", "passive", "casual")):
            return 3000
        return 1000

    def _build_personas_and_workload(
        self,
        draft_personas: list[Persona],
        scenarios: list[Scenario],
        target: Target,
    ) -> tuple[list[Persona], WorkloadModel]:
        valid_scenario_names = {s.name for s in scenarios}
        referenced_personas = {
            s.required_persona for s in scenarios if s.required_persona
        }

        filtered_personas: list[Persona] = []
        credential_roles = list(target.credential_refs.keys())
        used_credential_roles: set[str] = set()
        for persona in draft_personas:
            valid_persona_scenarios = [
                name
                for name in dict.fromkeys(persona.scenarios)
                if name in valid_scenario_names
            ]
            # Auto-link scenarios that explicitly name this persona.
            for s in scenarios:
                if (
                    s.required_persona == persona.name
                    and s.name not in valid_persona_scenarios
                ):
                    valid_persona_scenarios.append(s.name)

            if not valid_persona_scenarios and persona.name not in referenced_personas:
                if not scenarios:
                    continue
                valid_persona_scenarios = [scenarios[0].name]

            credential_role = persona.credential_role
            if credential_role not in target.credential_refs or credential_role in used_credential_roles:
                credential_role = (
                    next(
                        (role for role in credential_roles if role not in used_credential_roles),
                        None,
                    )
                    if persona.authentication_required
                    else None
                )
            if credential_role:
                used_credential_roles.add(credential_role)

            filtered_personas.append(
                persona.model_copy(
                    update={
                        "scenarios": valid_persona_scenarios,
                        "credential_role": credential_role,
                        # One credential role represents one account/session.
                        "target_virtual_users": (
                            1 if credential_role else persona.target_virtual_users
                        ),
                    }
                )
            )

        if not filtered_personas:
            return [], WorkloadModel(
                total_virtual_users=0,
                target_requests_per_second=0.0,
                duration_seconds=target.max_duration_seconds,
                persona_allocations=[],
                notes="No active personas matched grounded scenarios.",
            )

        # Enforce target.max_virtual_users deterministically.
        max_vus = target.max_virtual_users
        if len(filtered_personas) > max_vus:
            filtered_personas = filtered_personas[:max_vus]

        requested_total = sum(p.target_virtual_users for p in filtered_personas)
        if requested_total > max_vus:
            # Give every surviving persona at least 1 VU, then distribute remainder proportionally.
            allocated = [1] * len(filtered_personas)
            remaining = max_vus - len(filtered_personas)
            if remaining > 0 and requested_total > 0:
                weights = [p.target_virtual_users / requested_total for p in filtered_personas]
                extras = [int(remaining * w) for w in weights]
                for i, extra in enumerate(extras):
                    allocated[i] += extra
                leftover = max_vus - sum(allocated)
                for i in range(leftover):
                    allocated[i % len(allocated)] += 1
            filtered_personas = [
                p.model_copy(update={"target_virtual_users": vu})
                for p, vu in zip(filtered_personas, allocated)
            ]

        total_vus = sum(p.target_virtual_users for p in filtered_personas)
        max_rps = float(target.max_requests_per_second)
        target_rps = min(float(total_vus), max_rps)

        allocations: list[PersonaWorkloadAllocation] = []
        for persona in filtered_personas:
            share = persona.target_virtual_users / total_vus if total_vus > 0 else 0.0
            persona_rps = max(0.1, round(target_rps * share, 2))
            allocations.append(
                PersonaWorkloadAllocation(
                    persona_name=persona.name,
                    credential_role=persona.credential_role,
                    virtual_users=persona.target_virtual_users,
                    requests_per_second=persona_rps,
                    think_time_ms=self._estimate_think_time_ms(persona),
                    scenario_names=persona.scenarios,
                )
            )

        # Clamp rounding drift so sum(requests_per_second) <= target.max_requests_per_second.
        total_allocated_rps = round(sum(a.requests_per_second for a in allocations), 2)
        if total_allocated_rps > max_rps and total_allocated_rps > 0:
            scale = max_rps / total_allocated_rps
            allocations = [
                a.model_copy(
                    update={"requests_per_second": max(0.05, round(a.requests_per_second * scale, 2))}
                )
                for a in allocations
            ]
            total_allocated_rps = round(sum(a.requests_per_second for a in allocations), 2)

        workload_model = WorkloadModel(
            total_virtual_users=total_vus,
            target_requests_per_second=total_allocated_rps,
            duration_seconds=target.max_duration_seconds,
            persona_allocations=allocations,
            notes=(
                f"Capped within Target limits: {total_vus}/{target.max_virtual_users} VUs, "
                f"{total_allocated_rps}/{target.max_requests_per_second} RPS, "
                f"{target.max_duration_seconds}s duration."
            ),
        )

        return filtered_personas, workload_model
