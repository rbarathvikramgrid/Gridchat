import time
import logging
from contextlib import contextmanager, asynccontextmanager
from typing import AsyncGenerator, Generator

logger = logging.getLogger(__name__)


@contextmanager
def timer(operation_name: str) -> Generator[None, None, None]:
    start = time.perf_counter()
    try:
        yield
    finally:
        elapsed_ms = (time.perf_counter() - start) * 1000
        logger.info(f"{operation_name} took {elapsed_ms:.1f}ms")


class DatabaseTransaction:
    def __init__(self, session):
        self.session = session

    async def __aenter__(self):
        await self.session.begin_nested()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        if exc_type is not None:
            await self.session.rollback()
            logger.warning(f"Transaction rolled back due to: {exc_val}")
            return False
        else:
            await self.session.commit()


@asynccontextmanager
async def managed_websocket_broadcast(manager, room_id: int, user_id: int):
    logger.info(f"User {user_id} entering room {room_id} broadcast scope")
    try:
        yield
    except Exception as e:
        logger.error(f"Broadcast error in room {room_id}: {e}")
        raise
    finally:
        logger.info(f"User {user_id} exiting room {room_id} broadcast scope")
