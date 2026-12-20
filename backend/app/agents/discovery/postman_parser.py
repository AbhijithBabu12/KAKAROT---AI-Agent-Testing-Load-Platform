from typing import Any
from urllib.parse import urljoin, urlparse


def _resolve_postman_url(raw_url: Any, base_url: str, variables: dict[str, str]) -> str | None:
    if isinstance(raw_url, dict):
        url_str = raw_url.get("raw") or ""
        if not url_str and raw_url.get("path"):
            path_parts = [str(p) for p in raw_url.get("path", [])]
            url_str = "/" + "/".join(p.lstrip("/") for p in path_parts)
    elif isinstance(raw_url, str):
        url_str = raw_url
    else:
        return None

    url_str = url_str.strip()
    if not url_str:
        return None

    for key, val in variables.items():
        url_str = url_str.replace(f"{{{{{key}}}}}", val)

    # Strip any remaining unresolved {{baseUrl}} prefix to a relative path.
    if url_str.startswith("{{"):
        idx = url_str.find("}}")
        if idx != -1:
            url_str = url_str[idx + 2 :] or "/"

    if not url_str.startswith(("http://", "https://")):
        url_str = urljoin(base_url, url_str)

    parsed = urlparse(url_str)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return None
    return url_str


def parse_postman_collection(
    collection: dict[str, Any],
    base_url: str,
) -> list[dict[str, Any]]:
    """
    Extract normalized request entries from a Postman Collection v2.0/v2.1 dict.

    Returns a list of dicts compatible with DiscoveryResult.network_requests
    plus optional sample payload metadata.
    """
    if not isinstance(collection, dict):
        return []

    variables: dict[str, str] = {}
    for var in collection.get("variable") or []:
        if isinstance(var, dict) and var.get("key") and var.get("value") is not None:
            variables[str(var["key"])] = str(var["value"])

    extracted: list[dict[str, Any]] = []

    def walk_items(items: list[Any]) -> None:
        for item in items:
            if not isinstance(item, dict):
                continue
            nested = item.get("item")
            if isinstance(nested, list):
                walk_items(nested)
                continue

            req = item.get("request")
            if not isinstance(req, dict):
                continue

            method = str(req.get("method") or "GET").upper()
            resolved_url = _resolve_postman_url(req.get("url"), base_url, variables)
            if not resolved_url:
                continue

            body_raw = None
            body = req.get("body")
            if isinstance(body, dict) and body.get("mode") == "raw":
                body_raw = body.get("raw")

            extracted.append(
                {
                    "name": item.get("name") or resolved_url,
                    "url": resolved_url,
                    "method": method,
                    "resource_type": "fetch",
                    "headers": {
                        str(h.get("key")): str(h.get("value", ""))
                        for h in (req.get("header") or [])
                        if isinstance(h, dict) and h.get("key") and not h.get("disabled")
                    },
                    "body": body_raw,
                }
            )

    root_items = collection.get("item")
    if isinstance(root_items, list):
        walk_items(root_items)

    return extracted
