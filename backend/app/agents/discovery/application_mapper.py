import json
import re
from urllib.parse import urlparse

from app.schemas.llm import LLMRequest, LLMMessage

from app.agents.schemas.application import (
    ApplicationMap,
    AuthenticationInfo,
    PageInfo,
    APIEndpoint,
    Workflow,
    WebSocketInfo,
    DiscoveryEvidence,
    EvidenceType,
)

from app.agents.schemas.discovery import DiscoveryResult

from app.agents.discovery.prompts import (
    APPLICATION_MAPPING_SYSTEM_PROMPT,
)


class ApplicationMapper:

    def __init__(self, gateway):
        self.gateway = gateway

    async def map_application(
        self,
        discovery_data: dict,
        application_name: str,
    ) -> ApplicationMap:

        discovery = DiscoveryResult.model_validate(discovery_data)

        evidence_json = json.dumps(
            discovery.model_dump(mode="json"),
            indent=2,
        )

        request = LLMRequest(
            messages=[
                LLMMessage(
                    role="system",
                    content=APPLICATION_MAPPING_SYSTEM_PROMPT,
                ),
                LLMMessage(
                    role="user",
                    content=(
                        f"Application name: {application_name}\n\n"
                        "Analyze this discovery evidence and generate "
                        "an ApplicationMap.\n\n"
                        f"{evidence_json}"
                    ),
                ),
            ],
            temperature=0.1,
            max_tokens=4096,
            response_format="json_object",
        )

        result = await self.gateway.generate_structured(
            request=request,
            output_schema=ApplicationMap,
        )

        return self._validate_observations(
            result.data,
            discovery,
            application_name,
        )

    def _validate_observations(
        self,
        application_map: ApplicationMap,
        discovery: DiscoveryResult,
        application_name: str,
    ) -> ApplicationMap:

        # ---------------------------------------------
        # 1. Build observed pages
        # ---------------------------------------------

        observed_pages = []

        for page in discovery.visited_pages:

            url = str(page.url)

            evidence = DiscoveryEvidence(
                evidence_type=EvidenceType.OBSERVED,
                source=f"page:{url}",
                description=f"Browser visited {url}",
                confidence=1.0,
            )

            elements = []

            for button in page.buttons:
                if button.get("text"):
                    selector = button.get("selector")
                    elements.append(
                        f"Button: {button['text']}"
                        + (f" selector={selector}" if selector else "")
                    )

            for heading in page.headings:
                if heading.get("text"):
                    elements.append(
                        f"{heading.get('tag')}: "
                        f"{heading['text']}"
                    )

            for form in page.forms:
                elements.append(
                    f"Form: {form.get('method')} "
                    f"{form.get('action')}"
                )
                for field in form.get("fields", []):
                    selector = field.get("selector") or (
                        f"#{field['id']}" if field.get("id")
                        else f"[name='{field['name']}']" if field.get("name")
                        else None
                    )
                    field_details = [
                        f"tag={field.get('tag') or 'input'}",
                        f"type={field.get('type') or 'text'}",
                        f"name={field.get('name') or ''}",
                        f"label={field.get('label') or ''}",
                        f"placeholder={field.get('placeholder') or ''}",
                        f"aria_label={field.get('aria_label') or ''}",
                    ]
                    options = field.get("options") or []
                    if options:
                        opt_labels = [
                            str(o.get("value") or o.get("text") or "").strip()
                            for o in options
                            if isinstance(o, dict) and (o.get("value") or o.get("text"))
                        ]
                        if opt_labels:
                            field_details.append(f"options={opt_labels[:8]}")
                    if selector:
                        field_details.append(f"selector={selector}")
                    elements.append("Form field: " + ", ".join(field_details))

            for link in page.links:
                if link.get("text"):
                    selector = link.get("selector")
                    elements.append(
                        f"Link: {link['text']} "
                        f"({link.get('href')})"
                        + (f" selector={selector}" if selector else "")
                    )

            observed_pages.append(
                PageInfo(
                    name=page.title or urlparse(url).path or application_name,
                    url=page.url,
                    title=page.title,
                    elements=elements,
                    evidence=[evidence],
                )
            )

        observed_page_urls = {
            str(page.url)
            for page in discovery.visited_pages
        }

        # ---------------------------------------------
        # 2. Build observed API request index
        # ---------------------------------------------

        observed_requests = {}

        for request in discovery.network_requests:

            if request.resource_type not in ("fetch", "xhr"):
                continue

            parsed = urlparse(request.url)

            path = parsed.path or "/"

            key = (
                request.method.upper(),
                path,
            )

            observed_requests[key] = request

        responses = {
            response.url: response
            for response in discovery.network_responses
        }

        # ---------------------------------------------
        # 3. Validate API endpoints
        # ---------------------------------------------

        validated_endpoints = []

        for endpoint in application_map.api_endpoints:

            parsed = urlparse(endpoint.path)

            path = parsed.path or "/"

            key = (
                endpoint.method.upper(),
                path,
            )

            captured = observed_requests.get(key)

            if captured is None:
                continue

            response = responses.get(captured.url)

            validated_endpoints.append(
                APIEndpoint(
                    path=path,
                    method=key[0],
                    description=endpoint.description,
                    request_content_type=endpoint.request_content_type,
                    response_content_type=(
                        response.content_type if response else None
                    ),
                    # Authentication cannot be established
                    # merely from a captured request.
                    authentication_required=None,
                    evidence=[
                        DiscoveryEvidence(
                            evidence_type=EvidenceType.OBSERVED,
                            source=captured.url,
                            description=(
                                f"Captured {key[0]} request "
                                f"to {captured.url}"
                            ),
                            confidence=1.0,
                        )
                    ],
                )
            )

        # ---------------------------------------------
        # 4. Validate WebSocket connections
        # ---------------------------------------------

        observed_websockets = {
            websocket.url
            for websocket in discovery.websocket_connections
        }

        validated_websockets = []

        for websocket in application_map.websocket_connections:

            if websocket.url not in observed_websockets:
                continue

            validated_websockets.append(
                WebSocketInfo(
                    url=websocket.url,
                    purpose=websocket.purpose,
                    message_types=websocket.message_types,
                    evidence=[
                        DiscoveryEvidence(
                            evidence_type=EvidenceType.OBSERVED,
                            source=websocket.url,
                            description="WebSocket observed by Playwright.",
                            confidence=1.0,
                        )
                    ],
                )
            )

        # ---------------------------------------------
        # 5. Validate workflows
        # ---------------------------------------------

        observed_endpoint_paths = {
            endpoint.path
            for endpoint in validated_endpoints
        }

        validated_workflows = []

        for workflow in application_map.workflows:

            valid_pages = [
                page
                for page in workflow.related_pages
                if page in observed_page_urls
            ]

            valid_endpoints = [
                endpoint
                for endpoint in workflow.related_endpoints
                if endpoint in observed_endpoint_paths
            ]

            valid_evidence = []

            for evidence in workflow.evidence:

                if evidence.evidence_type == EvidenceType.OBSERVED:
                    # Preserve only evidence referencing an actual
                    # page or captured network request.
                    if (
                        evidence.source.startswith("page:")
                        and evidence.source[5:] in observed_page_urls
                    ):
                        valid_evidence.append(evidence)

                    elif evidence.source in {
                        request.url
                        for request in discovery.network_requests
                    }:
                        valid_evidence.append(evidence)

                elif evidence.evidence_type == EvidenceType.INFERRED:
                    valid_evidence.append(evidence)

            if not valid_evidence:
                continue

            validated_workflows.append(
                Workflow(
                    name=workflow.name,
                    description=workflow.description,
                    steps=workflow.steps,
                    related_pages=valid_pages,
                    related_endpoints=valid_endpoints,
                    evidence=valid_evidence,
                )
            )

        # ---------------------------------------------
        # 6. Authentication validation
        # ---------------------------------------------

        authentication = None
        observed_login_page = None
        for page in discovery.visited_pages:
            has_password_input = any(
                str(field.get("type", "")).lower() == "password"
                for form in page.forms
                for field in form.get("fields", [])
            )
            page_signals = " ".join(
                [
                    str(page.url),
                    page.title or "",
                    *(str(button.get("text", "")) for button in page.buttons),
                    *(str(heading.get("text", "")) for heading in page.headings),
                ]
            ).lower()
            looks_like_login = bool(
                re.search(r"\b(login|log in|sign in|signin|authentication|auth)\b", page_signals)
            )
            looks_like_signup = bool(
                re.search(r"\b(sign up|signup|register|create account)\b", page_signals)
            )
            if has_password_input and looks_like_login and not looks_like_signup:
                observed_login_page = page
                break

        if application_map.authentication:

            auth = application_map.authentication

            valid_auth_evidence = [
                evidence
                for evidence in auth.evidence
                if evidence.evidence_type == EvidenceType.OBSERVED
                and (
                    evidence.source in observed_page_urls
                    or evidence.source.startswith("page:")
                    and evidence.source[5:] in observed_page_urls
                )
            ]

            if valid_auth_evidence:
                authentication = auth.model_copy(
                    update={
                        "evidence": valid_auth_evidence
                    }
                )

        if authentication is None and observed_login_page is not None:
            authentication = AuthenticationInfo(
                authentication_type="form",
                login_url=observed_login_page.url,
                session_based=True,
                evidence=[
                    DiscoveryEvidence(
                        evidence_type=EvidenceType.OBSERVED,
                        source=f"page:{observed_login_page.url}",
                        description=(
                            "Observed a password field in a visited form."
                        ),
                        confidence=1.0,
                    )
                ],
            )

        # ---------------------------------------------
        # 7. Final ApplicationMap
        # ---------------------------------------------

        return ApplicationMap(
            application_name=application_name,
            base_url=discovery.target_url,
            pages=observed_pages,
            api_endpoints=validated_endpoints,
            workflows=validated_workflows,
            websocket_connections=validated_websockets,
            authentication=authentication,
            discovery_summary=application_map.discovery_summary,
        )
