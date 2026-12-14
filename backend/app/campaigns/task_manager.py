import asyncio
from collections.abc import Awaitable, Callable
import logging

logger = logging.getLogger(__name__)


class CampaignTaskManager:

    def __init__(self):
        self._tasks: dict[str, asyncio.Task] = {}
        self._lock = asyncio.Lock()

    async def submit(
        self,
        campaign_id: str,
        task_factory: Callable[[], Awaitable],
    ) -> None:
        async with self._lock:
            existing_task = self._tasks.get(campaign_id)

            if existing_task and not existing_task.done():
                raise ValueError(
                    f"Campaign {campaign_id} is already running."
                )

            task = asyncio.create_task(
                task_factory(),
                name=f"campaign-{campaign_id}",
            )

            self._tasks[campaign_id] = task

            task.add_done_callback(
                lambda completed_task: self._on_task_done(
                    campaign_id,
                    completed_task,
                )
            )

            logger.info(
                "Campaign task scheduled | campaign_id=%s",
                campaign_id,
            )

    def _on_task_done(
        self,
        campaign_id: str,
        task: asyncio.Task,
    ) -> None:
        if self._tasks.get(campaign_id) is task:
            self._tasks.pop(campaign_id, None)

        if task.cancelled():
            logger.warning(
                "Campaign task cancelled | campaign_id=%s",
                campaign_id,
            )
            return

        exception = task.exception()
        if exception:
            logger.error(
                "Campaign task failed | campaign_id=%s | error=%s",
                campaign_id,
                exception,
                exc_info=exception,
            )

    async def wait_for_task(
        self,
        campaign_id: str,
    ) -> None:
        task = self._tasks.get(campaign_id)
        if task:
            await asyncio.shield(task)

    def is_running(self, campaign_id: str) -> bool:
        task = self._tasks.get(campaign_id)
        return task is not None and not task.done()

    def active_campaign_ids(self) -> list[str]:
        return [
            campaign_id
            for campaign_id, task in self._tasks.items()
            if not task.done()
        ]

    async def cancel(self, campaign_id: str) -> bool:
        """Cancel a running campaign task and wait for its cleanup."""
        async with self._lock:
            task = self._tasks.get(campaign_id)
            if task is None or task.done():
                return False
            task.cancel()

        await asyncio.gather(task, return_exceptions=True)
        return True

    async def shutdown(
        self,
        timeout: float = 30.0,
    ) -> None:
        tasks = list(self._tasks.values())

        if not tasks:
            return

        logger.info(
            "Waiting for %s campaign tasks to finish",
            len(tasks),
        )

        _, pending = await asyncio.wait(
            tasks,
            timeout=timeout,
        )

        if pending:
            logger.warning(
                "Cancelling %s unfinished campaign tasks",
                len(pending),
            )

            for task in pending:
                task.cancel()

            await asyncio.gather(
                *pending,
                return_exceptions=True,
            )

        logger.info("Campaign task manager shutdown complete")
