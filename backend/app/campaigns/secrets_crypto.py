import base64
import hashlib
import json
import os
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import settings

_ENCRYPTED_PREFIX = "enc:v1:"
_MEMORY_FALLBACK_KEY: bytes | None = None


def _derive_fernet_key(secret: str) -> bytes:
    raw = secret.strip().encode("utf-8")
    try:
        Fernet(raw)
        return raw
    except (ValueError, TypeError):
        return base64.urlsafe_b64encode(hashlib.sha256(raw).digest())


def _resolve_fernet(database_path: str) -> Fernet:
    global _MEMORY_FALLBACK_KEY

    configured = (settings.KAKAROT_SECRET_KEY or "").strip()
    if configured:
        return Fernet(_derive_fernet_key(configured))

    if database_path == ":memory:":
        if _MEMORY_FALLBACK_KEY is None:
            _MEMORY_FALLBACK_KEY = Fernet.generate_key()
        return Fernet(_MEMORY_FALLBACK_KEY)

    db_dir = Path(database_path).resolve().parent
    db_dir.mkdir(parents=True, exist_ok=True)
    key_file = db_dir / ".kakarot.secret.key"

    if key_file.exists():
        stored = key_file.read_bytes().strip()
        if stored:
            return Fernet(_derive_fernet_key(stored.decode("utf-8")))

    generated = Fernet.generate_key()
    key_file.write_bytes(generated)
    try:
        os.chmod(key_file, 0o600)
    except OSError:
        pass
    return Fernet(generated)


def encrypt_secrets(accounts: list[dict], database_path: str) -> str:
    """Encrypt campaign test-account payloads with Fernet before SQLite storage."""
    plaintext = json.dumps(accounts).encode("utf-8")
    token = _resolve_fernet(database_path).encrypt(plaintext).decode("ascii")
    return f"{_ENCRYPTED_PREFIX}{token}"


def decrypt_secrets(payload: str, database_path: str) -> list[dict]:
    """Decrypt encrypted secrets (or gracefully parse legacy plaintext JSON)."""
    if not payload:
        return []

    if payload.startswith(_ENCRYPTED_PREFIX):
        token = payload[len(_ENCRYPTED_PREFIX) :].encode("ascii")
        try:
            decrypted = _resolve_fernet(database_path).decrypt(token)
            data = json.loads(decrypted.decode("utf-8"))
            return data if isinstance(data, list) else []
        except (InvalidToken, json.JSONDecodeError, ValueError):
            return []

    try:
        data = json.loads(payload)
        return data if isinstance(data, list) else []
    except json.JSONDecodeError:
        return []
