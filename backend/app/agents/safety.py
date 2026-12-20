import ipaddress
import socket
from urllib.parse import urlparse

from app.agents.schemas.execution import SafetyCheckResult
from app.agents.schemas.planning import WorkloadModel
from app.agents.schemas.scenarios import Scenario
from app.agents.schemas.target import Target, TargetEnvironment
from app.core.config import settings


_METADATA_HOSTNAMES = {
    "169.254.169.254",
    "metadata.google.internal",
    "metadata",
    "metadata.azure.internal",
}

_LOCAL_HOSTNAMES = {
    "localhost",
    "localhost.localdomain",
    "ip6-localhost",
    "ip6-loopback",
}


def should_block_private_networks() -> bool:
    """Return True when private/loopback target IPs should be blocked (default in production)."""
    if settings.BLOCK_PRIVATE_NETWORK_TARGETS is not None:
        return settings.BLOCK_PRIVATE_NETWORK_TARGETS
    return settings.APP_ENV.strip().lower() == "production"


def _is_disallowed_ip(
    ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address,
    block_private_networks: bool,
) -> bool:
    # Always block cloud metadata & link-local addresses in every environment.
    if ip_obj.is_link_local or ip_obj.is_unspecified or ip_obj.is_multicast:
        return True
    if block_private_networks and (
        ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_reserved
    ):
        return True
    return False


def is_public_routable_url(
    url: str,
    block_private_networks: bool | None = None,
) -> tuple[bool, str | None]:
    """
    Validate that url does not point to cloud metadata endpoints or (when
    block_private_networks is enabled) loopback/private/internal addresses.
    """
    try:
        parsed = urlparse(url)
    except (ValueError, TypeError):
        return False, "Malformed URL"

    hostname = (parsed.hostname or "").lower().rstrip(".")
    if not hostname:
        return False, "URL is missing a hostname"

    if hostname in _METADATA_HOSTNAMES:
        return False, f"Cloud metadata host '{hostname}' is forbidden"

    block_private = (
        should_block_private_networks()
        if block_private_networks is None
        else block_private_networks
    )

    if block_private and (
        hostname in _LOCAL_HOSTNAMES
        or hostname.endswith((".local", ".internal", ".localhost"))
    ):
        return False, f"Internal/loopback host '{hostname}' is blocked in production"

    try:
        literal_ip = ipaddress.ip_address(hostname)
    except ValueError:
        literal_ip = None

    if literal_ip is not None:
        if _is_disallowed_ip(literal_ip, block_private):
            return False, f"Target IP '{hostname}' is not permitted"
        return True, None

    if block_private:
        try:
            infos = socket.getaddrinfo(hostname, None, type=socket.SOCK_STREAM)
        except OSError:
            infos = []
        for info in infos:
            addr = info[4][0]
            try:
                resolved_ip = ipaddress.ip_address(addr.split("%", 1)[0])
            except ValueError:
                continue
            if _is_disallowed_ip(resolved_ip, block_private):
                return (
                    False,
                    f"Host '{hostname}' resolves to non-public IP '{resolved_ip}'",
                )

    return True, None


def is_url_in_allowed_domains(
    url: str,
    allowed_domains: list[str] | set[str],
    allow_ws: bool = False,
) -> bool:
    """Return True if url uses a permitted scheme, passes SSRF checks, and belongs to allowed_domains."""
    if not url or not allowed_domains:
        return False

    try:
        parsed = urlparse(url)
    except (ValueError, TypeError):
        return False

    allowed_schemes = {"http", "https"}
    if allow_ws:
        allowed_schemes |= {"ws", "wss"}

    if parsed.scheme.lower() not in allowed_schemes:
        return False

    hostname = (parsed.hostname or "").lower().rstrip(".")
    if not hostname:
        return False

    routable, _ = is_public_routable_url(url)
    if not routable:
        return False

    normalized_domains = {
        d.lower().strip().rstrip(".")
        for d in allowed_domains
        if d and d.strip()
    }
    return any(
        hostname == domain or hostname.endswith("." + domain)
        for domain in normalized_domains
    )


def evaluate_campaign_safety(
    target_data: dict,
    scenarios_data: list[dict] | None = None,
    workload_data: dict | None = None,
    application_map_data: dict | None = None,
) -> SafetyCheckResult:
    """
    Deterministically verify target scope, production guardrails, workload
    bounds, and scenario/websocket URL domains before any worker runs.
    """
    checks: list[str] = []
    violations: list[str] = []

    try:
        target = Target.model_validate(target_data)
        checks.append("Target configuration validated")
    except Exception as exc:
        return SafetyCheckResult(
            approved=False,
            checks=checks,
            violations=[f"Invalid target configuration: {exc}"],
        )

    if not target.allowed_domains:
        violations.append("Target allowed_domains cannot be empty")
    else:
        checks.append(f"Allowed domains configured: {target.allowed_domains}")

    if (
        target.environment == TargetEnvironment.PRODUCTION
        and not target.allow_production
    ):
        violations.append(
            "Production environment execution requires allow_production=True"
        )
    else:
        checks.append(f"Environment permitted: {target.environment.value}")

    routable, ssrf_reason = is_public_routable_url(str(target.target_url))
    if not routable:
        violations.append(
            f"Target URL blocked by SSRF protection: {ssrf_reason}"
        )
    elif not is_url_in_allowed_domains(
        str(target.target_url),
        target.allowed_domains,
        allow_ws=False,
    ):
        violations.append(
            f"Target URL '{target.target_url}' is outside allowed_domains"
        )
    else:
        checks.append("Target URL matches allowed_domains and SSRF guardrails")

    if workload_data is not None:
        try:
            workload = WorkloadModel.model_validate(workload_data)
            if workload.total_virtual_users > target.max_virtual_users:
                violations.append(
                    f"Planned virtual users ({workload.total_virtual_users}) exceed "
                    f"target limit ({target.max_virtual_users})"
                )
            if workload.target_requests_per_second > target.max_requests_per_second:
                violations.append(
                    f"Planned RPS ({workload.target_requests_per_second}) exceed "
                    f"target limit ({target.max_requests_per_second})"
                )
            if workload.duration_seconds > target.max_duration_seconds:
                violations.append(
                    f"Planned duration ({workload.duration_seconds}s) exceeds "
                    f"target limit ({target.max_duration_seconds}s)"
                )
            checks.append("WorkloadModel checked against Target limits")
        except Exception as exc:
            violations.append(f"Invalid WorkloadModel: {exc}")

    for raw_scenario in scenarios_data or []:
        try:
            scenario = Scenario.model_validate(raw_scenario)
        except Exception as exc:
            violations.append(f"Invalid scenario payload: {exc}")
            continue

        for page_url in scenario.target_pages:
            if page_url.startswith(("http://", "https://")) and not is_url_in_allowed_domains(
                page_url,
                target.allowed_domains,
            ):
                violations.append(
                    f"Scenario '{scenario.name}' page '{page_url}' is outside allowed_domains"
                )

        for endpoint in scenario.target_endpoints:
            # Handle either '/api/foo' or 'POST https://other.com/api/foo'
            parts = endpoint.strip().split(None, 1)
            candidate_url = parts[1] if len(parts) == 2 else parts[0]
            if candidate_url.startswith(("http://", "https://")) and not is_url_in_allowed_domains(
                candidate_url,
                target.allowed_domains,
            ):
                violations.append(
                    f"Scenario '{scenario.name}' endpoint '{endpoint}' is outside allowed_domains"
                )

    for ws in (application_map_data or {}).get("websocket_connections", []):
        ws_url = ws.get("url") if isinstance(ws, dict) else getattr(ws, "url", None)
        if ws_url and not is_url_in_allowed_domains(
            ws_url,
            target.allowed_domains,
            allow_ws=True,
        ):
            violations.append(
                f"WebSocket '{ws_url}' is outside allowed_domains"
            )

    if not violations:
        checks.append("All planned URLs and endpoints reside within allowed_domains")

    return SafetyCheckResult(
        approved=len(violations) == 0,
        checks=checks,
        violations=violations,
    )
