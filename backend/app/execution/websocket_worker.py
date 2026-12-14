import asyncio
from collections.abc import Callable
import time
from typing import Any

import websockets

from app.agents.safety import is_url_in_allowed_domains
from app.agents.schemas.application import WebSocketInfo
from app.agents.schemas.execution import ExecutionRequestRecord
from app.agents.schemas.target import Target


class WebSocketWorker:
    """Tests WebSocket connectivity and message latency within Target scope."""

    def __init__(
        self,
        connect_fn: Callable[..., Any] | None = None,
        connect_timeout: float = 5.0,
    ):
        self.connect_fn = connect_fn or websockets.connect
        self.connect_timeout = connect_timeout

    async def execute(
        self,
        target: Target,
        websocket_connections: list[WebSocketInfo],
        concurrency: int = 1,
    ) -> tuple[list[ExecutionRequestRecord], int]:
        allowed_ws = [
            ws
            for ws in websocket_connections
            if is_url_in_allowed_domains(
                ws.url,
                target.allowed_domains,
                allow_ws=True,
            )
        ]

        if not allowed_ws:
            return [], 0

        records: list[ExecutionRequestRecord] = []
        messages_sent = 0
        lock = asyncio.Lock()
        worker_count = max(1, min(concurrency, target.max_virtual_users, 5))

        async def test_connection(ws_info: WebSocketInfo) -> None:
            nonlocal messages_sent
            start = time.perf_counter()
            success = False
            error_msg: str | None = None
            sent_here = 0

            try:
                async with self.connect_fn(
                    ws_info.url,
                    open_timeout=self.connect_timeout,
                ) as ws:
                    await ws.send('{"type":"ping"}')
                    sent_here += 1
                    try:
                        await asyncio.wait_for(ws.recv(), timeout=1.0)
                    except TimeoutError:
                        # Server may push events only on auction changes.
                        pass
                    success = True
            except Exception as exc:
                error_msg = f"{type(exc).__name__}: {exc}"

            latency_ms = round((time.perf_counter() - start) * 1000, 2)

            async with lock:
                messages_sent += sent_here
                records.append(
                    ExecutionRequestRecord(
                        scenario_name="WebSocket Connection Check",
                        persona_name="WebSocket Worker",
                        worker_type="websocket",
                        method="WS",
                        url=ws_info.url,
                        status_code=101 if success else None,
                        latency_ms=latency_ms,
                        success=success,
                        error=error_msg,
                    )
                )

        tasks = [
            asyncio.create_task(test_connection(ws_info))
            for ws_info in allowed_ws
            for _ in range(worker_count)
        ]
        await asyncio.gather(*tasks)

        return records, messages_sent
