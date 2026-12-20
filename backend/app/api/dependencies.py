import hmac

from fastapi import Header, HTTPException, Request

from app.core.config import settings
from app.llm.gateway import LLMGateway


def get_llm_gateway(request: Request) -> LLMGateway:
    """FastAPI dependency returning the initialized LLMGateway or raising 503."""
    gateway = getattr(request.app.state, "llm_gateway", None)
    if gateway is None:
        raise HTTPException(
            status_code=503,
            detail="LLM Gateway is not initialized",
        )
    return gateway


def require_api_key(
    authorization: str | None = Header(default=None),
    x_kakarot_key: str | None = Header(default=None),
) -> None:
    """
    Enforce API key authentication when APP_API_KEY is configured.

    Accepts either `X-Kakarot-Key: <key>` or `Authorization: Bearer <key>`.
    When APP_API_KEY is unset/empty (local dev & unit tests), requests pass through.
    """
    expected = (settings.APP_API_KEY or "").strip()
    if not expected:
        return

    supplied = (x_kakarot_key or "").strip()
    if not supplied and authorization:
        scheme, _, token = authorization.strip().partition(" ")
        if scheme.lower() == "bearer":
            supplied = token.strip()

    if not supplied or not hmac.compare_digest(supplied, expected):
        raise HTTPException(
            status_code=401,
            detail="Invalid or missing Kakarot API key.",
        )
