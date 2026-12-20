import pytest

from app.core.config import settings


@pytest.fixture(autouse=True)
def _isolate_auth_settings(monkeypatch):
    """Ensure local developer .env auth settings do not leak into unit tests."""
    monkeypatch.setattr(settings, "APP_API_KEY", None)
    monkeypatch.setattr(settings, "SUPABASE_URL", None)
    monkeypatch.setattr(settings, "SUPABASE_JWT_SECRET", None)
