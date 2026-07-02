import asyncio
import logging
from typing import Any, Coroutine, TypeVar

logger = logging.getLogger(__name__)

T = TypeVar("T")


async def gather_with_errors(*coroutines: Coroutine) -> list[Any]:
    results = await asyncio.gather(*coroutines, return_exceptions=True)

    successes = []
    for i, result in enumerate(results):
        if isinstance(result, Exception):
            logger.error(f"Coroutine {i} failed: {result}")
        else:
            successes.append(result)

    return successes


async def run_with_timeout(coroutine: Coroutine, timeout_seconds: float) -> Any:
    return await asyncio.wait_for(coroutine, timeout=timeout_seconds)


class AsyncQueue:
    def __init__(self, maxsize: int = 1000):
        self._queue: asyncio.Queue = asyncio.Queue(maxsize=maxsize)

    async def put(self, item: Any) -> None:
        await self._queue.put(item)

    async def get(self) -> Any:
        return await self._queue.get()

    def task_done(self) -> None:
        self._queue.task_done()

    @property
    def size(self) -> int:
        return self._queue.qsize()

    async def drain(self, batch_size: int = 50) -> list[Any]:
        batch = []
        for _ in range(batch_size):
            try:
                item = self._queue.get_nowait()
                batch.append(item)
                self._queue.task_done()
            except asyncio.QueueEmpty:
                break
        return batch
