import hmac
from typing import Literal

from fastapi import Header, HTTPException, Request
import jwt
from jwt import PyJWKClient
from pydantic import BaseModel

from app.core.config import settings
from app.llm.gateway import LLMGateway

_JWKS_CLIENTS: dict[str, PyJWKClient] = {}


class AuthenticatedUser(BaseModel):
    """Identity resolved from Supabase JWT, service API key, or local dev mode."""

    user_id: str
    email: str | None = None
    is_admin: bool = False
    auth_type: Literal["supabase", "api_key", "local"] = "local"


def _get_jwks_client(supabase_url: str) -> PyJWKClient:
    jwks_url = f"{supabase_url.rstrip('/')}/auth/v1/.well-known/jwks.json"
    client = _JWKS_CLIENTS.get(jwks_url)
    if client is None:
        client = PyJWKClient(jwks_url, cache_keys=True, lifespan=3600)
        _JWKS_CLIENTS[jwks_url] = client
    return client


def verify_supabase_token(token: str) -> AuthenticatedUser:
    """Verify a Supabase access JWT via HS256 secret and/or project JWKS."""
    supabase_url = (settings.SUPABASE_URL or "").strip().rstrip("/")
    jwt_secret = (settings.SUPABASE_JWT_SECRET or "").strip()

    try:
        header = jwt.get_unverified_header(token)
        alg = str(header.get("alg") or "HS256")
    except jwt.PyJWTError as exc:
        raise HTTPException(status_code=401, detail="Invalid access token.") from exc

    issuer = f"{supabase_url}/auth/v1" if supabase_url else None
    decode_kwargs: dict = {
        "audience": "authenticated",
        "options": {"verify_aud": True},
    }
    if issuer:
        decode_kwargs["issuer"] = issuer

    try:
        if alg.startswith("HS"):
            if not jwt_secret:
                raise HTTPException(
                    status_code=401,
                    detail="Supabase HS256 verification is not configured.",
                )
            payload = jwt.decode(
                token,
                jwt_secret,
                algorithms=[alg],
                **decode_kwargs,
            )
        else:
            if not supabase_url:
                raise HTTPException(
                    status_code=401,
                    detail="Supabase JWKS URL is not configured.",
                )
            signing_key = _get_jwks_client(supabase_url).get_signing_key_from_jwt(token)
            payload = jwt.decode(
                token,
                signing_key.key,
                algorithms=[alg],
                **decode_kwargs,
            )
    except HTTPException:
        raise
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired session token.",
        ) from exc

    sub = str(payload.get("sub") or "").strip()
    if not sub:
        raise HTTPException(status_code=401, detail="Access token missing subject.")

    email = payload.get("email")
    return AuthenticatedUser(
        user_id=sub,
        email=str(email) if email else None,
        is_admin=False,
        auth_type="supabase",
    )


def get_llm_gateway(request: Request) -> LLMGateway:
    """FastAPI dependency returning the initialized LLMGateway or raising 503."""
    gateway = getattr(request.app.state, "llm_gateway", None)
    if gateway is None:
        raise HTTPException(
            status_code=503,
            detail="LLM Gateway is not initialized",
        )
    return gateway


def get_current_user(
    authorization: str | None = Header(default=None),
    x_kakarot_key: str | None = Header(default=None),
) -> AuthenticatedUser:
    """
    Resolve the caller identity:
    1. If neither Supabase Auth nor APP_API_KEY is configured, allow local-dev access.
    2. Accept a matching APP_API_KEY via `X-Kakarot-Key` or `Authorization: Bearer`.
    3. Verify Supabase user JWT via `Authorization: Bearer <token>`.
    """
    api_key = (settings.APP_API_KEY or "").strip()
    supabase_enabled = bool(
        (settings.SUPABASE_URL or "").strip()
        or (settings.SUPABASE_JWT_SECRET or "").strip()
    )

    if not api_key and not supabase_enabled:
        return AuthenticatedUser(user_id="local-dev", is_admin=True, auth_type="local")

    if api_key and x_kakarot_key:
        if hmac.compare_digest(x_kakarot_key.strip(), api_key):
            return AuthenticatedUser(
                user_id="service-admin",
                is_admin=True,
                auth_type="api_key",
            )
        raise HTTPException(status_code=401, detail="Invalid or missing Kakarot API key.")

    bearer_token = ""
    if authorization:
        scheme, _, raw_token = authorization.strip().partition(" ")
        if scheme.lower() == "bearer":
            bearer_token = raw_token.strip()

    if api_key and bearer_token and hmac.compare_digest(bearer_token, api_key):
        return AuthenticatedUser(
            user_id="service-admin",
            is_admin=True,
            auth_type="api_key",
        )

    if supabase_enabled:
        if not bearer_token:
            raise HTTPException(
                status_code=401,
                detail="Authentication required. Please sign in.",
            )
        return verify_supabase_token(bearer_token)

    raise HTTPException(
        status_code=401,
        detail="Invalid or missing Kakarot API key.",
    )


def require_api_key(
    authorization: str | None = Header(default=None),
    x_kakarot_key: str | None = Header(default=None),
) -> AuthenticatedUser:
    """Compatibility alias enforcing authentication via get_current_user."""
    return get_current_user(authorization=authorization, x_kakarot_key=x_kakarot_key)
