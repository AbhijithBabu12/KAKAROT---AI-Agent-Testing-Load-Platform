from datetime import datetime, timedelta, timezone
import json

import aiosqlite
from fastapi import FastAPI
import httpx
import jwt
from langgraph.checkpoint.memory import InMemorySaver
import pytest

from app.agents.core.graph import build_kakarot_graph
from app.agents.discovery.website_explorer import WebsiteExplorer
from app.agents.safety import (
    evaluate_campaign_safety,
    is_public_routable_url,
    is_url_in_allowed_domains,
)
from app.api.routes import campaigns as campaign_routes
from app.campaigns.database import CampaignDatabase
from app.campaigns.repository import CampaignRepository
from app.campaigns.task_manager import CampaignTaskManager
from app.core.config import settings
from app.llm.gateway import LLMGateway
from app.llm.retry import RetryManager
from app.main import app


@pytest.mark.asyncio
async def test_api_key_guard_enforced_when_configured(monkeypatch):
    monkeypatch.setattr(settings, "APP_API_KEY", "top-secret-key")
    app.state.llm_gateway = LLMGateway(
        providers={},
        default_provider="groq",
        retry_manager=RetryManager(max_retries=0, initial_delay=0, max_delay=0, jitter=False),
    )

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        # Health checks remain open for Docker/load balancers
        health_res = await client.get("/api/v1/health")
        assert health_res.status_code == 200

        # Protected routes reject missing or wrong keys
        missing_res = await client.get("/api/v1/llm/providers/health")
        assert missing_res.status_code == 401

        wrong_res = await client.get(
            "/api/v1/llm/providers/health",
            headers={"X-Kakarot-Key": "wrong-key"},
        )
        assert wrong_res.status_code == 401

        # Accepts X-Kakarot-Key or Authorization: Bearer
        header_res = await client.get(
            "/api/v1/llm/providers/health",
            headers={"X-Kakarot-Key": "top-secret-key"},
        )
        assert header_res.status_code == 200

        bearer_res = await client.get(
            "/api/v1/llm/providers/health",
            headers={"Authorization": "Bearer top-secret-key"},
        )
        assert bearer_res.status_code == 200


def test_ssrf_blocks_metadata_always_and_private_ips_in_production(monkeypatch):
    # Cloud metadata is blocked regardless of environment
    monkeypatch.setattr(settings, "APP_ENV", "development")
    monkeypatch.setattr(settings, "BLOCK_PRIVATE_NETWORK_TARGETS", None)

    ok_meta, _ = is_public_routable_url("http://169.254.169.254/latest/meta-data/")
    assert not ok_meta
    assert not is_url_in_allowed_domains(
        "http://169.254.169.254/latest/meta-data/",
        ["169.254.169.254"],
    )

    ok_gcp, _ = is_public_routable_url("http://metadata.google.internal/computeMetadata/v1/")
    assert not ok_gcp

    explorer_meta = WebsiteExplorer(allowed_domains=["169.254.169.254"])
    assert not explorer_meta._is_allowed_domain("http://169.254.169.254/latest/")

    # Production mode blocks loopback and RFC1918 private addresses
    monkeypatch.setattr(settings, "APP_ENV", "production")
    for blocked_url in (
        "http://127.0.0.1:8000/admin",
        "http://localhost:3000/",
        "http://10.0.0.12/secret",
        "http://192.168.1.50/config",
        "http://service.internal/api",
    ):
        allowed, _ = is_public_routable_url(blocked_url)
        assert not allowed

    safety = evaluate_campaign_safety(
        target_data={
            "name": "Internal Probe",
            "target_url": "http://127.0.0.1:8000/",
            "environment": "staging",
            "objective": "Verify internal endpoint access",
            "allowed_domains": ["127.0.0.1"],
        }
    )
    assert not safety.approved
    assert any("SSRF" in v for v in safety.violations)


@pytest.mark.asyncio
async def test_campaign_secrets_encrypted_at_rest_and_legacy_compatible(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "KAKAROT_SECRET_KEY", "test-passphrase-for-kakarot")

    db_path = tmp_path / "encrypted.db"
    db = CampaignDatabase(str(db_path))
    await db.initialize()
    repo = CampaignRepository(str(db_path))

    await repo.create(
        campaign_id="camp-enc-1",
        name="Encrypted Auth Test",
        target={
            "name": "App",
            "target_url": "https://staging.example.com",
            "objective": "Verify encrypted credentials at rest",
        },
    )

    await repo.save_secrets(
        "camp-enc-1",
        [{"role": "bidder", "username": "u1@example.com", "password": "super-secret-pw"}],
    )

    # Confirm raw SQLite column does not store plaintext secret
    async with aiosqlite.connect(str(db_path)) as conn:
        async with conn.execute(
            "SELECT secrets_json FROM campaign_secrets WHERE campaign_id = ?",
            ("camp-enc-1",),
        ) as cursor:
            row = await cursor.fetchone()
    assert row is not None
    raw_stored = row[0]
    assert raw_stored.startswith("enc:v1:")
    assert "super-secret-pw" not in raw_stored

    # Repository returns decrypted credentials cleanly
    loaded = await repo.get_secrets("camp-enc-1")
    assert loaded == [
        {"role": "bidder", "username": "u1@example.com", "password": "super-secret-pw"}
    ]

    # Backward compatibility: legacy plaintext JSON rows still decode cleanly
    async with aiosqlite.connect(str(db_path)) as conn:
        await conn.execute(
            "UPDATE campaign_secrets SET secrets_json = ? WHERE campaign_id = ?",
            (json.dumps([{"role": "legacy", "username": "old", "password": "pw"}]), "camp-enc-1"),
        )
        await conn.commit()

    legacy_loaded = await repo.get_secrets("camp-enc-1")
    assert legacy_loaded == [{"role": "legacy", "username": "old", "password": "pw"}]


def _make_supabase_jwt(sub: str, secret: str, issuer: str, expired: bool = False) -> str:
    now = datetime.now(timezone.utc)
    exp = now - timedelta(minutes=5) if expired else now + timedelta(minutes=30)
    return jwt.encode(
        {
            "sub": sub,
            "email": f"{sub}@example.com",
            "aud": "authenticated",
            "iss": issuer,
            "iat": int(now.timestamp()),
            "exp": int(exp.timestamp()),
        },
        secret,
        algorithm="HS256",
    )


@pytest.mark.asyncio
async def test_supabase_jwt_enforces_user_isolation_and_active_quota(tmp_path, monkeypatch):
    jwt_secret = "unit-test-supabase-jwt-secret-key-32bytes"
    supabase_url = "https://demo.supabase.co"
    issuer = f"{supabase_url}/auth/v1"

    monkeypatch.setattr(settings, "APP_API_KEY", None)
    monkeypatch.setattr(settings, "SUPABASE_URL", supabase_url)
    monkeypatch.setattr(settings, "SUPABASE_JWT_SECRET", jwt_secret)
    monkeypatch.setattr(settings, "MAX_ACTIVE_CAMPAIGNS_PER_USER", 1)

    db_path = tmp_path / "supabase_auth.db"
    db = CampaignDatabase(str(db_path))
    await db.initialize()

    test_app = FastAPI()
    test_app.state.campaign_repository = CampaignRepository(str(db_path))
    test_app.state.campaign_task_manager = CampaignTaskManager()
    test_app.state.campaign_locks = {}
    test_app.state.campaign_execution_enabled = False
    test_app.state.campaign_graph = build_kakarot_graph(
        checkpointer=InMemorySaver(),
        discovery_node_fn=lambda _state: {
            "discovery_result": {"target_url": "https://example.com", "discovery_status": "completed"},
            "discovery_status": "completed",
            "application_map": {"application_name": "App", "base_url": "https://example.com", "pages": [], "api_endpoints": [], "websocket_connections": [], "auth_mechanisms": []},
        },
        planning_node_fn=lambda _state: {"scenarios": [], "personas": [], "workflow_dependencies": []},
    )
    test_app.include_router(campaign_routes.router, prefix="/api/v1/campaigns")

    alice_token = _make_supabase_jwt("user-alice", jwt_secret, issuer)
    bob_token = _make_supabase_jwt("user-bob", jwt_secret, issuer)
    expired_token = _make_supabase_jwt("user-alice", jwt_secret, issuer, expired=True)

    transport = httpx.ASGITransport(app=test_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        # Unauthenticated & expired requests are rejected
        assert (await client.get("/api/v1/campaigns")).status_code == 401
        assert (
            await client.get(
                "/api/v1/campaigns",
                headers={"Authorization": f"Bearer {expired_token}"},
            )
        ).status_code == 401

        # Alice creates two campaigns
        payload = {
            "name": "Alice Test 1",
            "target": {
                "name": "Staging",
                "target_url": "https://staging.example.com",
                "objective": "Verify checkout under auth",
            },
        }
        c1_res = await client.post(
            "/api/v1/campaigns",
            json=payload,
            headers={"Authorization": f"Bearer {alice_token}"},
        )
        assert c1_res.status_code == 201
        c1_id = c1_res.json()["id"]

        c2_res = await client.post(
            "/api/v1/campaigns",
            json={**payload, "name": "Alice Test 2"},
            headers={"Authorization": f"Bearer {alice_token}"},
        )
        assert c2_res.status_code == 201
        c2_id = c2_res.json()["id"]

        # Bob cannot see or touch Alice's campaign
        bob_list = await client.get(
            "/api/v1/campaigns",
            headers={"Authorization": f"Bearer {bob_token}"},
        )
        assert bob_list.status_code == 200
        assert bob_list.json() == []

        bob_get = await client.get(
            f"/api/v1/campaigns/{c1_id}",
            headers={"Authorization": f"Bearer {bob_token}"},
        )
        assert bob_get.status_code == 404

        bob_del = await client.delete(
            f"/api/v1/campaigns/{c1_id}",
            headers={"Authorization": f"Bearer {bob_token}"},
        )
        assert bob_del.status_code == 404

        # Per-user active quota blocks 2nd concurrent run when 1st is active
        await test_app.state.campaign_repository.update_status(
            c1_id, status="discovering", current_stage="discovery"
        )
        quota_res = await client.post(
            f"/api/v1/campaigns/{c2_id}/discover",
            headers={"Authorization": f"Bearer {alice_token}"},
        )
        assert quota_res.status_code == 409
        assert "Active campaign limit reached" in quota_res.json()["detail"]

