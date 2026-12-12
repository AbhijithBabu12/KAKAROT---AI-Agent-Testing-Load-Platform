import time
import asyncio

from dataclasses import dataclass
from enum import Enum

import logging

logger = logging.getLogger(__name__)

class CircuitState(str, Enum):

    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


@dataclass
class ProviderHealthState:

    failure_count: int = 0
    success_count: int = 0

    circuit_state: CircuitState = CircuitState.CLOSED

    cooldown_until: float = 0.0

    probe_in_progress: bool = False

    lock: asyncio.Lock | None = None


class ProviderHealthMonitor:

    def __init__(
        self,
        providers: list[str],
        failure_threshold: int = 3,
        cooldown_seconds: int = 30,
    ):

        self.failure_threshold = failure_threshold
        self.cooldown_seconds = cooldown_seconds

        self.states = {
            provider: ProviderHealthState(
                lock=asyncio.Lock()
            )
            for provider in providers
        }

    async def acquire_permission(
        self,
        provider: str,
    ) -> bool:

        state = self.states.get(provider)

        if state is None:
            return False

        async with state.lock:

            now = time.monotonic()

            # Circuit is open.
            if state.circuit_state == CircuitState.OPEN:

                if now < state.cooldown_until:
                    return False

                # Cooldown expired.
                state.circuit_state = CircuitState.HALF_OPEN

            # Only one recovery probe is allowed.
            if state.circuit_state == CircuitState.HALF_OPEN:

                if state.probe_in_progress:
                    return False

                state.probe_in_progress = True
                
                logger.warning(
                    "%s entering HALF_OPEN",
                    provider,
                )
                
                return True

            # Normal healthy operation.
            return True

    async def record_success(self, provider: str):

        state = self.states.get(provider)

        if state is None:
            return

        async with state.lock:

            state.success_count += 1
            state.failure_count = 0

            state.circuit_state = CircuitState.CLOSED

            state.cooldown_until = 0.0
            state.probe_in_progress = False
            
            logger.info(
                "%s circuit CLOSED",
                provider,
            )
            
    async def record_failure(self, provider: str):

        state = self.states.get(provider)

        if state is None:
            return

        async with state.lock:

            state.failure_count += 1

            state.probe_in_progress = False

            if (
                state.circuit_state == CircuitState.HALF_OPEN
                or state.failure_count >= self.failure_threshold
            ):

                state.circuit_state = CircuitState.OPEN

                state.cooldown_until = (
                    time.monotonic() + self.cooldown_seconds
                )
                
                logger.warning(
                    "%s circuit OPEN. Cooldown: %ss",
                    provider,
                    self.cooldown_seconds,
                )

    async def release_probe(self, provider: str):

        state = self.states.get(provider)

        if state is None:
            return

        async with state.lock:

            if state.circuit_state == CircuitState.HALF_OPEN:
                state.probe_in_progress = False

                logger.info(
                    "%s recovery probe released",
                    provider,
                )
                

    async def get_status(self, provider: str):

        state = self.states.get(provider)

        if state is None:
            return None

        async with state.lock:

            remaining = max(
                0.0,
                state.cooldown_until - time.monotonic(),
            )

            return {
                "provider": provider,
                "circuit_state": state.circuit_state.value,
                "is_healthy": (
                    state.circuit_state == CircuitState.CLOSED
                ),
                "is_available": (
                    state.circuit_state == CircuitState.CLOSED
                    or (
                        state.circuit_state == CircuitState.HALF_OPEN
                        and not state.probe_in_progress
                    )
                ),
                "failure_count": state.failure_count,
                "success_count": state.success_count,
                "cooldown_remaining": round(remaining, 2),
                "probe_in_progress": state.probe_in_progress,
            }