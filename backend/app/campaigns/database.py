from pathlib import Path

import aiosqlite


class CampaignDatabase:

    def __init__(self, database_path: str):
        self.database_path = Path(database_path)

    async def initialize(self) -> None:
        """Create the database directory, campaign table, and indexes."""

        self.database_path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        async with aiosqlite.connect(self.database_path, timeout=10.0) as db:
            await db.execute("PRAGMA journal_mode=WAL")
            await db.execute("PRAGMA foreign_keys=ON")

            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS campaigns (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    target TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'created',
                    current_stage TEXT NOT NULL DEFAULT 'created',
                    retry_count INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    error TEXT
                )
                """
            )

            # Safe schema migration for pre-existing databases.
            async with db.execute("PRAGMA table_info(campaigns)") as cursor:
                columns = {row[1] for row in await cursor.fetchall()}

            if "retry_count" not in columns:
                await db.execute(
                    "ALTER TABLE campaigns ADD COLUMN retry_count INTEGER NOT NULL DEFAULT 0"
                )

            await db.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_campaigns_created_at
                ON campaigns(created_at)
                """
            )

            await db.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_campaigns_status
                ON campaigns(status)
                """
            )

            await db.commit()
