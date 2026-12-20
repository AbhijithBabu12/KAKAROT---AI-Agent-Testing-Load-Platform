from collections.abc import Sequence
from datetime import datetime, timezone
import json

import aiosqlite

from app.campaigns.secrets_crypto import decrypt_secrets, encrypt_secrets


class CampaignConflictError(ValueError):
    """Raised when a campaign cannot transition from its current status."""


class CampaignRepository:

    def __init__(self, database_path: str, timeout: float = 10.0):
        self.database_path = database_path
        self.timeout = timeout

    @staticmethod
    def _timestamp() -> str:
        return datetime.now(timezone.utc).isoformat()

    @staticmethod
    def _serialize_row(row: aiosqlite.Row) -> dict:
        campaign = dict(row)
        campaign["target"] = json.loads(campaign["target"])
        return campaign

    def _connect(self) -> aiosqlite.Connection:
        return aiosqlite.connect(self.database_path, timeout=self.timeout)

    async def save_secrets(
        self,
        campaign_id: str,
        accounts: list[dict],
    ) -> None:
        now = self._timestamp()
        encrypted_payload = encrypt_secrets(accounts, self.database_path)
        async with self._connect() as db:
            await db.execute("PRAGMA foreign_keys=ON")
            await db.execute(
                """
                INSERT INTO campaign_secrets (campaign_id, secrets_json, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(campaign_id) DO UPDATE SET
                    secrets_json = excluded.secrets_json,
                    updated_at = excluded.updated_at
                """,
                (campaign_id, encrypted_payload, now),
            )
            await db.commit()

    async def get_secrets(self, campaign_id: str) -> list[dict]:
        async with self._connect() as db:
            async with db.execute(
                "SELECT secrets_json FROM campaign_secrets WHERE campaign_id = ?",
                (campaign_id,),
            ) as cursor:
                row = await cursor.fetchone()
        if row is None:
            return []
        return decrypt_secrets(row[0], self.database_path)

    async def create(
        self,
        campaign_id: str,
        name: str,
        target: dict,
        owner_id: str | None = None,
    ) -> dict:
        now = self._timestamp()

        async with self._connect() as db:
            await db.execute(
                """
                INSERT INTO campaigns (
                    id,
                    name,
                    target,
                    owner_id,
                    status,
                    current_stage,
                    retry_count,
                    created_at,
                    updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    campaign_id,
                    name,
                    json.dumps(target),
                    owner_id,
                    "created",
                    "created",
                    0,
                    now,
                    now,
                ),
            )
            await db.commit()

        return await self.get(campaign_id)

    async def get(self, campaign_id: str) -> dict | None:
        async with self._connect() as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM campaigns WHERE id = ?",
                (campaign_id,),
            ) as cursor:
                row = await cursor.fetchone()

        if row is None:
            return None

        return self._serialize_row(row)

    async def delete(self, campaign_id: str) -> bool:
        async with self._connect() as db:
            await db.execute("PRAGMA foreign_keys=ON")
            cursor = await db.execute(
                "DELETE FROM campaigns WHERE id = ?",
                (campaign_id,),
            )
            await db.commit()
        return cursor.rowcount > 0

    async def update_status(
        self,
        campaign_id: str,
        status: str,
        current_stage: str | None = None,
        error: str | None = None,
    ) -> dict | None:
        now = self._timestamp()

        async with self._connect() as db:
            await db.execute(
                """
                UPDATE campaigns
                SET
                    status = ?,
                    current_stage = COALESCE(?, current_stage),
                    error = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    status,
                    current_stage,
                    error,
                    now,
                    campaign_id,
                ),
            )
            await db.commit()

        return await self.get(campaign_id)

    async def transition_status(
        self,
        campaign_id: str,
        expected_statuses: Sequence[str],
        new_status: str,
        current_stage: str | None = None,
        error: str | None = None,
        increment_retry: bool = False,
    ) -> dict | None:
        """
        Atomically transition campaign status only if its current status matches
        one of expected_statuses.

        Returns None if the campaign does not exist, or raises
        CampaignConflictError if the current status does not match.
        """
        if not expected_statuses:
            raise ValueError("expected_statuses must not be empty")

        now = self._timestamp()
        placeholders = ", ".join("?" for _ in expected_statuses)
        retry_delta = 1 if increment_retry else 0

        async with self._connect() as db:
            await db.execute("BEGIN IMMEDIATE")
            try:
                cursor = await db.execute(
                    f"""
                    UPDATE campaigns
                    SET
                        status = ?,
                        current_stage = COALESCE(?, current_stage),
                        error = ?,
                        retry_count = retry_count + ?,
                        updated_at = ?
                    WHERE id = ? AND status IN ({placeholders})
                    """,
                    (
                        new_status,
                        current_stage,
                        error,
                        retry_delta,
                        now,
                        campaign_id,
                        *expected_statuses,
                    ),
                )

                if cursor.rowcount == 0:
                    db.row_factory = aiosqlite.Row
                    async with db.execute(
                        "SELECT status FROM campaigns WHERE id = ?",
                        (campaign_id,),
                    ) as check_cursor:
                        existing = await check_cursor.fetchone()

                    await db.rollback()

                    if existing is None:
                        return None

                    raise CampaignConflictError(
                        f"Campaign cannot transition from status '{existing['status']}' "
                        f"to '{new_status}' (expected one of {list(expected_statuses)})."
                    )

                await db.commit()
            except Exception:
                if db.in_transaction:
                    await db.rollback()
                raise

        return await self.get(campaign_id)

    async def list_all(self, owner_id: str | None = None) -> list[dict]:
        async with self._connect() as db:
            db.row_factory = aiosqlite.Row
            if owner_id is not None:
                async with db.execute(
                    """
                    SELECT * FROM campaigns
                    WHERE owner_id = ?
                    ORDER BY created_at DESC
                    """,
                    (owner_id,),
                ) as cursor:
                    rows = await cursor.fetchall()
            else:
                async with db.execute(
                    """
                    SELECT * FROM campaigns
                    ORDER BY created_at DESC
                    """
                ) as cursor:
                    rows = await cursor.fetchall()

        return [self._serialize_row(row) for row in rows]

    async def count_active_by_owner(
        self,
        owner_id: str,
        statuses: Sequence[str],
    ) -> int:
        if not statuses:
            return 0

        placeholders = ", ".join("?" for _ in statuses)
        async with self._connect() as db:
            async with db.execute(
                f"""
                SELECT COUNT(*) FROM campaigns
                WHERE owner_id = ? AND status IN ({placeholders})
                """,
                (owner_id, *statuses),
            ) as cursor:
                row = await cursor.fetchone()
        return int(row[0]) if row else 0

    async def list_by_statuses(self, statuses: Sequence[str]) -> list[dict]:
        if not statuses:
            return []

        placeholders = ", ".join("?" for _ in statuses)

        async with self._connect() as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                f"""
                SELECT * FROM campaigns
                WHERE status IN ({placeholders})
                ORDER BY created_at ASC
                """,
                tuple(statuses),
            ) as cursor:
                rows = await cursor.fetchall()

        return [self._serialize_row(row) for row in rows]
