import json
from urllib.parse import urlparse

from app.schemas.llm import LLMRequest, LLMMessage

from app.agents.schemas.application import (
    ApplicationMap,
    PageInfo,
    APIEndpoint,
    WebSocketInfo,
    DiscoveryEvidence,
    EvidenceType,
)

from app.agents.discovery.prompts import (
    APPLICATION_MAPPING_SYSTEM_PROMPT,
)


class ApplicationMapper:

    def __init__(self, gateway):
        self.gateway = gateway

    async def map_application(
        self,
        discovery_data: dict,
    ) -> ApplicationMap:

        # Prepare the evidence for the LLM.
        evidence_json = json.dumps(
            discovery_data,
            indent=2,
            default=str,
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
                        "Analyze the following website discovery "
                        "evidence and generate an ApplicationMap.\n\n"
                        f"{evidence_json}"
                    ),
                ),
            ],
            temperature=0.1,
            max_tokens=4096,
            response_format="json_object",
        )

        # Generate structured output through our existing gateway.
        result = await self.gateway.generate_structured(
            request=request,
            output_schema=ApplicationMap,
        )

        # Never trust the LLM's claims about observed functionality.
        return self._validate_observations(
            result.data,
            discovery_data,
        )

    def _validate_observations(
        self,
        application_map: ApplicationMap,
        discovery_data: dict,
    ) -> ApplicationMap:

        observed_url = discovery_data["url"]

        # --------------------------------------------------
        # 1. Validate the visited page
        # --------------------------------------------------

        page_evidence = DiscoveryEvidence(
            evidence_type=EvidenceType.OBSERVED,
            source=f"page:{observed_url}",
            description=(
                f"Browser visited {observed_url}. "
                f"Page title: {discovery_data.get('title')}"
            ),
            confidence=1.0,
        )

        observed_page = PageInfo(
            name=(
                discovery_data.get("title")
                or urlparse(observed_url).hostname
                or "Unknown Page"
            ),
            url=observed_url,
            title=discovery_data.get("title"),
            elements=self._extract_elements(discovery_data),
            evidence=[page_evidence],
        )

        # --------------------------------------------------
        # 2. Build the actual captured API request set
        # --------------------------------------------------

        observed_requests = {}

        for item in discovery_data.get("requests", []):

            if item.get("resource_type") not in ("fetch", "xhr"):
                continue

            parsed = urlparse(item["url"])

            path = parsed.path or "/"

            if parsed.query:
                path += f"?{parsed.query}"

            method = item["method"].upper()

            key = (method, path)

            observed_requests[key] = item

        # Index responses to enrich endpoint metadata.
        responses = {
            item["url"]: item
            for item in discovery_data.get("responses", [])
        }

        # --------------------------------------------------
        # 3. Accept only endpoints that were actually captured
        # --------------------------------------------------

        validated_endpoints = []

        for endpoint in application_map.api_endpoints:

            parsed = urlparse(endpoint.path)

            path = parsed.path or "/"

            if parsed.query:
                path += f"?{parsed.query}"

            key = (endpoint.method.upper(), path)

            captured_request = observed_requests.get(key)

            if not captured_request:
                continue

            response = responses.get(captured_request["url"], {})

            endpoint_evidence = DiscoveryEvidence(
                evidence_type=EvidenceType.OBSERVED,
                source=captured_request["url"],
                description=(
                    f"Captured {key[0]} request "
                    f"to {captured_request['url']}"
                ),
                confidence=1.0,
            )

            validated_endpoints.append(
                APIEndpoint(
                    path=path,
                    method=key[0],
                    description=endpoint.description,
                    request_content_type=endpoint.request_content_type,
                    response_content_type=response.get("content_type"),
                    authentication_required=(
                        endpoint.authentication_required
                    ),
                    evidence=[endpoint_evidence],
                )
            )

        # --------------------------------------------------
        # 4. Validate WebSocket connections
        # --------------------------------------------------

        observed_websockets = {
            item["url"]
            for item in discovery_data.get("websockets", [])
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
                            description=(
                                "WebSocket connection observed "
                                "during browser discovery."
                            ),
                            confidence=1.0,
                        )
                    ],
                )
            )

        # --------------------------------------------------
        # 5. Return the validated application map
        # --------------------------------------------------

        return ApplicationMap(
            application_name=application_map.application_name,
            base_url=discovery_data["url"],
            pages=[observed_page],
            api_endpoints=validated_endpoints,
            workflows=application_map.workflows,
            websocket_connections=validated_websockets,
            authentication=application_map.authentication,
            discovery_summary=application_map.discovery_summary,
        )

    @staticmethod
    def _extract_elements(discovery_data: dict) -> list[str]:

        elements = []

        for button in discovery_data.get("buttons", []):
            if button.get("text"):
                elements.append(
                    f"Button: {button['text']}"
                )

        for form in discovery_data.get("forms", []):
            elements.append(
                f"Form: {form.get('method', 'GET')} "
                f"{form.get('action', '')}"
            )

        for heading in discovery_data.get("headings", []):
            if heading.get("text"):
                elements.append(
                    f"{heading.get('tag')}: {heading['text']}"
                )

        for link in discovery_data.get("links", []):
            if link.get("text"):
                elements.append(
                    f"Link: {link['text']} ({link['href']})"
                )

        return elements