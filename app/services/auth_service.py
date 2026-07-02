import logging
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.core.security import hash_password, verify_password, create_access_token
from app.core.exceptions import UserAlreadyExistsError, InvalidCredentialsError
from app.models.user import User
from app.schemas.user import UserCreate
from app.schemas.auth import TokenResponse
from app.schemas.user import UserRead
from app.utils.decorators import log_execution

logger = logging.getLogger(__name__)


class AuthService:
    def __init__(self, db: AsyncSession):
        self.db = db

    @log_execution
    async def register_user(self, user_data: UserCreate) -> TokenResponse:
        existing = await self.db.execute(
            select(User).where(User.email == user_data.email.lower())
        )
        if existing.scalar_one_or_none() is not None:
            raise UserAlreadyExistsError(user_data.email)

        existing_username = await self.db.execute(
            select(User).where(User.username == user_data.username.lower())
        )
        if existing_username.scalar_one_or_none() is not None:
            raise UserAlreadyExistsError(f"username {user_data.username}")

        user = User(
            email=user_data.email.lower(),
            username=user_data.username.lower(),
            hashed_password=hash_password(user_data.password),
        )
        self.db.add(user)
        await self.db.flush()

        logger.info(f"New user registered: {user.email} (id={user.id})")

        token = create_access_token(data={"sub": str(user.id)})

        return TokenResponse(
            access_token=token,
            user=UserRead.model_validate(user),
        )

    @log_execution
    async def login_user(self, email: str, password: str) -> TokenResponse:
        result = await self.db.execute(
            select(User).where(User.email == email.lower())
        )
        user = result.scalar_one_or_none()

        if user is None or not verify_password(password, user.hashed_password):
            raise InvalidCredentialsError()

        if not user.is_active:
            raise InvalidCredentialsError()

        token = create_access_token(data={"sub": str(user.id)})

        return TokenResponse(
            access_token=token,
            user=UserRead.model_validate(user),
        )
