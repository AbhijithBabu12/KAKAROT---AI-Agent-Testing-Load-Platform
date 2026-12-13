
import json
from datetime import datetime, timezone

import aiosqlite


class CampaignRepository:

    def __init__(self, database_path: str):
        self.database_path = database_path

    @staticmethod
    def _timestamp() -> str:
        return datetime.now(timezone.utc).isoformat()

    async def create(
        self,
        campaign_id: str,
        name: str,
        target: dict,
    ) -> dict:

        now = self._timestamp()

        async with aiosqlite.connect(self.database_path) as db:

            await db.execute(
                """
                INSERT INTO campaigns (
                    id,
                    name,
                    target,
                    status,
                    current_stage,
                    created_at,
                    updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    campaign_id,
                    name,
                    json.dumps(target),
                    "created",
                    "created",
                    now,
                    now,
                ),
            )

            await db.commit()

        return await self.get(campaign_id)

    async def get(self, campaign_id: str) -> dict | None:

        async with aiosqlite.connect(self.database_path) as db:

            db.row_factory = aiosqlite.Row

            async with db.execute(
                "SELECT * FROM campaigns WHERE id = ?",
                (campaign_id,),
            ) as cursor:

                row = await cursor.fetchone()

        if row is None:
            return None

        campaign = dict(row)
        campaign["target"] = json.loads(campaign["target"])

        return campaign

    async def update_status(
        self,
        campaign_id: str,
        status: str,
        current_stage: str | None = None,
        error: str | None = None,
    ) -> dict | None:

        now = self._timestamp()

        async with aiosqlite.connect(self.database_path) as db:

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

    async def list_all(self) -> list[dict]:

        async with aiosqlite.connect(self.database_path) as db:

            db.row_factory = aiosqlite.Row

            async with db.execute(
                """
                SELECT * FROM campaigns
                ORDER BY created_at DESC
                """
            ) as cursor:

                rows = await cursor.fetchall()

        campaigns = []

        for row in rows:
            campaign = dict(row)
            campaign["target"] = json.loads(campaign["target"])
            campaigns.append(campaign)

        return campaigns
