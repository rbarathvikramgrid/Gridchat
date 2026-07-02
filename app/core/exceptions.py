from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError


class GridChatException(Exception):
    def __init__(self, message: str, status_code: int = 400):
        self.message = message
        self.status_code = status_code
        super().__init__(message)


class UserAlreadyExistsError(GridChatException):
    def __init__(self, email: str):
        super().__init__(f"User with email '{email}' already exists", status_code=409)


class InvalidCredentialsError(GridChatException):
    def __init__(self):
        super().__init__("Invalid email or password", status_code=401)


class RoomNotFoundError(GridChatException):
    def __init__(self, room_id: int):
        super().__init__(f"Room {room_id} not found", status_code=404)


class NotRoomMemberError(GridChatException):
    def __init__(self):
        super().__init__("You are not a member of this room", status_code=403)


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(GridChatException)
    async def gridchat_exception_handler(request: Request, exc: GridChatException):
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.message, "type": type(exc).__name__},
        )

    @app.exception_handler(IntegrityError)
    async def integrity_error_handler(request: Request, exc: IntegrityError):
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content={"detail": "Resource already exists", "type": "IntegrityError"},
        )

    @app.exception_handler(Exception)
    async def generic_exception_handler(request: Request, exc: Exception):
        from app.core.config import settings
        detail = str(exc) if settings.DEBUG else "An internal server error occurred"
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": detail, "type": "InternalServerError"},
        )
