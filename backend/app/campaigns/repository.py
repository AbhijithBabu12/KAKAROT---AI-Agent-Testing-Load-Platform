from collections.abc import Sequence
from datetime import datetime, timezone
import json

import aiosqlite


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

    async def create(
        self,
        campaign_id: str,
        name: str,
        target: dict,
    ) -> dict:
        now = self._timestamp()

        async with self._connect() as db:
            await db.execute(
                """
                INSERT INTO campaigns (
                    id,
                    name,
                    target,
                    status,
                    current_stage,
                    retry_count,
                    created_at,
                    updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    campaign_id,
                    name,
                    json.dumps(target),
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

    async def list_all(self) -> list[dict]:
        async with self._connect() as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                """
                SELECT * FROM campaigns
                ORDER BY created_at DESC
                """
            ) as cursor:
                rows = await cursor.fetchall()

        return [self._serialize_row(row) for row in rows]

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
