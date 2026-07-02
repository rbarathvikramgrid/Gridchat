import time
import logging
import functools
from typing import Callable, Any

logger = logging.getLogger(__name__)


def log_execution(func: Callable) -> Callable:
    @functools.wraps(func)
    async def wrapper(*args, **kwargs):
        func_name = func.__qualname__
        logger.debug(f"→ {func_name} called")
        start = time.perf_counter()
        try:
            result = await func(*args, **kwargs)
            elapsed = (time.perf_counter() - start) * 1000
            logger.debug(f"← {func_name} completed in {elapsed:.1f}ms")
            return result
        except Exception as e:
            elapsed = (time.perf_counter() - start) * 1000
            logger.error(f"✗ {func_name} failed after {elapsed:.1f}ms: {e}")
            raise

    return wrapper


def retry(max_attempts: int = 3, delay: float = 0.1, exceptions: tuple = (Exception,)):
    def decorator(func: Callable) -> Callable:
        @functools.wraps(func)
        async def wrapper(*args, **kwargs):
            last_exception = None
            for attempt in range(1, max_attempts + 1):
                try:
                    return await func(*args, **kwargs)
                except exceptions as e:
                    last_exception = e
                    if attempt < max_attempts:
                        wait = delay * (2 ** (attempt - 1))
                        logger.warning(
                            f"{func.__name__} attempt {attempt}/{max_attempts} failed: {e}. "
                            f"Retrying in {wait:.2f}s"
                        )
                        import asyncio
                        await asyncio.sleep(wait)
                    else:
                        logger.error(f"{func.__name__} failed after {max_attempts} attempts")
            raise last_exception
        return wrapper
    return decorator


def require_room_member(func: Callable) -> Callable:
    @functools.wraps(func)
    async def wrapper(*args, **kwargs):
        user_id = kwargs.get("user_id")
        room_id = kwargs.get("room_id")

        if user_id and room_id:
            service = args[0]
            if hasattr(service, "_check_membership"):
                is_member = await service._check_membership(user_id=user_id, room_id=room_id)
                if not is_member:
                    from app.core.exceptions import NotRoomMemberError
                    raise NotRoomMemberError()

        return await func(*args, **kwargs)
    return wrapper
