
from pathlib import Path

import aiosqlite


class CampaignDatabase:

    def __init__(self, database_path: str):
        self.database_path = Path(database_path)

    async def initialize(self) -> None:
        """Create the database directory and campaign table."""

        self.database_path.parent.mkdir(
            parents=True,
            exist_ok=True
        )

        async with aiosqlite.connect(self.database_path) as db:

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
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    error TEXT
                )
                """
            )

            await db.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_campaigns_created_at
                ON campaigns(created_at)
                """
            )

            await db.commit()
