from dataclasses import dataclass
import json
import os
from typing import Any

from dotenv import dotenv_values, find_dotenv


@dataclass(frozen=True)
class ResolvedCredential:
    """In-memory credential resolved from vault accounts or environment references."""

    role: str
    username: str | None = None
    password: str | None = None
    token: str | None = None


class CredentialResolver:
    """Resolves Target.credential_refs and campaign test_accounts safely."""

    @staticmethod
    def resolve(
        credential_refs: dict[str, str],
        test_accounts: list[dict[str, Any]] | None = None,
    ) -> dict[str, ResolvedCredential]:
        resolved: dict[str, ResolvedCredential] = {}

        # 1. Direct campaign test accounts stored in secure vault table
        for account in test_accounts or []:
            role = str(account.get("role") or "").strip()
            if not role:
                continue
            username = (account.get("username") or "").strip() or None
            password = account.get("password") or None
            token = (account.get("token") or "").strip() or None
            if username or password or token:
                resolved[role] = ResolvedCredential(
                    role=role,
                    username=username,
                    password=password,
                    token=token,
                )

        # 2. Environment variable references (env:VAR_NAME or VAR_NAME)
        env_file = find_dotenv(usecwd=True)
        env_file_values = dotenv_values(env_file) if env_file else {}

        for role, ref in credential_refs.items():
            if role in resolved:
                continue
            if not ref or ref.startswith("vault:"):
                continue

            env_key = ref[4:].strip() if ref.startswith("env:") else ref.strip()
            raw_value = (
                os.environ.get(env_key) or env_file_values.get(env_key)
                if env_key
                else None
            )
            if not raw_value:
                continue

            raw_value = raw_value.strip()
            if raw_value.startswith("{"):
                try:
                    data = json.loads(raw_value)
                    resolved[role] = ResolvedCredential(
                        role=role,
                        username=data.get("username"),
                        password=data.get("password"),
                        token=data.get("token"),
                    )
                    continue
                except json.JSONDecodeError:
                    pass

            if ":" in raw_value:
                username, password = raw_value.split(":", 1)
                resolved[role] = ResolvedCredential(
                    role=role,
                    username=username,
                    password=password,
                )
            else:
                resolved[role] = ResolvedCredential(
                    role=role,
                    token=raw_value,
                )

        return resolved
