from fastapi import APIRouter

from app.api.v1.routes.auth import router as auth_router
from app.api.v1.routes.rooms import router as rooms_router
from app.api.v1.routes.messages import router as messages_router
from app.api.v1.routes.users import router as users_router

api_router = APIRouter(prefix="/api/v1")

api_router.include_router(auth_router)
api_router.include_router(rooms_router)
api_router.include_router(messages_router)
api_router.include_router(users_router)
