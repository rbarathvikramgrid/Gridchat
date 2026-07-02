from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI, WebSocket, Query
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.core.exceptions import register_exception_handlers
from app.api.v1.router import api_router
from app.websocket.manager import manager
from app.websocket.handlers import handle_websocket_connection
from app.core.security import decode_access_token

logging.basicConfig(
    level=logging.DEBUG if settings.DEBUG else logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info(f"Starting {settings.APP_NAME}...")
    yield
    logger.info(f"Shutting down {settings.APP_NAME}...")
    from app.db.session import engine
    await engine.dispose()


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.APP_NAME,
        description="Real-time chat with WebSockets and JWT auth",
        version="1.0.0",
        docs_url="/docs" if settings.DEBUG else None,
        redoc_url="/redoc" if settings.DEBUG else None,
        lifespan=lifespan,
    )

    if settings.DEBUG:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=["*"],
            allow_credentials=False,
            allow_methods=["*"],
            allow_headers=["*"],
        )
    else:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.ALLOWED_ORIGINS,
            allow_origin_regex=r"http://192\.168\.\d+\.\d+(:\d+)?",
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    register_exception_handlers(app)

    app.include_router(api_router)

    @app.websocket("/ws/{room_id}")
    async def websocket_endpoint(
        websocket: WebSocket,
        room_id: int,
        token: str = Query(...),
    ):
        await websocket.accept()

        payload = decode_access_token(token)
        if payload is None:
            await websocket.close(code=4001, reason="Invalid token")
            return

        user_id = payload.get("sub")
        if user_id is None:
            await websocket.close(code=4001, reason="Invalid token payload")
            return

        from sqlalchemy import select
        from app.models.user import User
        from app.models.room import RoomMember
        from app.db.session import AsyncSessionLocal

        async with AsyncSessionLocal() as db:
            result = await db.execute(select(User).where(User.id == int(user_id)))
            current_user = result.scalar_one_or_none()

            if current_user is None or not current_user.is_active:
                await websocket.close(code=4001, reason="User not found or inactive")
                return

            membership = await db.execute(
                select(RoomMember).where(
                    RoomMember.user_id == current_user.id,
                    RoomMember.room_id == room_id,
                )
            )
            if membership.scalar_one_or_none() is None:
                await websocket.close(code=4003, reason="Not a room member")
                return

        await handle_websocket_connection(
            websocket=websocket,
            room_id=room_id,
            current_user=current_user,
        )

    @app.get("/health", tags=["Health"])
    async def health_check():
        return {
            "status": "healthy",
            "app": settings.APP_NAME,
            "active_connections": sum(
                len(conns) for conns in manager.rooms.values()
            ),
        }

    return app


app = create_app()
