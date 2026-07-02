import logging
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc, not_, exists
from sqlalchemy.orm import selectinload

from app.models.message import Message, UserMessageDelete
from app.models.room import RoomMember
from app.schemas.message import MessageRead
from app.core.exceptions import RoomNotFoundError, NotRoomMemberError
from app.utils.generators import chunk_messages, process_message_pipeline
from app.utils.decorators import log_execution

logger = logging.getLogger(__name__)


class MessageService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def _check_membership(self, user_id: int, room_id: int) -> bool:
        result = await self.db.execute(
            select(RoomMember).where(
                RoomMember.user_id == user_id,
                RoomMember.room_id == room_id,
            )
        )
        return result.scalar_one_or_none() is not None

    @log_execution
    async def get_room_messages(
        self,
        room_id: int,
        user_id: int,
        limit: int = 50,
        before_id: int | None = None,
    ) -> list[MessageRead]:
        is_member = await self._check_membership(user_id=user_id, room_id=room_id)
        if not is_member:
            raise NotRoomMemberError()

        deleted_for_me_subq = (
            select(UserMessageDelete.message_id)
            .where(UserMessageDelete.user_id == user_id)
            .scalar_subquery()
        )

        query = (
            select(Message)
            .where(
                Message.room_id == room_id,
                Message.is_deleted == False,
                Message.id.not_in(deleted_for_me_subq),
            )
            .options(selectinload(Message.sender))
            .order_by(desc(Message.id))
            .limit(min(limit, 100))
        )

        if before_id is not None:
            query = query.where(Message.id < before_id)

        result = await self.db.execute(query)
        messages = result.scalars().all()

        processed = list(process_message_pipeline(list(messages)))

        return [
            MessageRead(
                id=msg.id,
                content=msg.content,
                room_id=msg.room_id,
                sender_id=msg.sender_id,
                sender_username=msg.sender.username if msg.sender else None,
                is_deleted=msg.is_deleted,
                read_at=msg.read_at,
                created_at=msg.created_at,
            )
            for msg in messages
        ]

    @log_execution
    async def delete_message(
        self,
        message_id: int,
        user_id: int,
    ) -> bool:
        result = await self.db.execute(
            select(Message).where(Message.id == message_id)
        )
        message = result.scalar_one_or_none()

        if message is None:
            return False

        if message.sender_id != user_id:
            raise NotRoomMemberError()

        message.is_deleted = True
        message.content = "[This message was deleted]"
        self.db.add(message)
        await self.db.flush()
        return True

    @log_execution
    async def delete_message_for_me(self, message_id: int, user_id: int) -> bool:
        result = await self.db.execute(select(Message).where(Message.id == message_id))
        if result.scalar_one_or_none() is None:
            return False

        existing = await self.db.execute(
            select(UserMessageDelete).where(
                UserMessageDelete.user_id == user_id,
                UserMessageDelete.message_id == message_id,
            )
        )
        if existing.scalar_one_or_none() is None:
            self.db.add(UserMessageDelete(user_id=user_id, message_id=message_id))
            await self.db.flush()
        return True

    @log_execution
    async def search_messages(
        self, room_id: int, user_id: int, query: str, limit: int = 30
    ) -> list[MessageRead]:
        is_member = await self._check_membership(user_id=user_id, room_id=room_id)
        if not is_member:
            raise NotRoomMemberError()

        result = await self.db.execute(
            select(Message)
            .where(
                Message.room_id == room_id,
                Message.is_deleted == False,
                Message.content.ilike(f"%{query}%"),
            )
            .options(selectinload(Message.sender))
            .order_by(desc(Message.id))
            .limit(min(limit, 50))
        )
        messages = result.scalars().all()
        return [
            MessageRead(
                id=msg.id,
                content=msg.content,
                room_id=msg.room_id,
                sender_id=msg.sender_id,
                sender_username=msg.sender.username if msg.sender else None,
                is_deleted=msg.is_deleted,
                read_at=msg.read_at,
                created_at=msg.created_at,
            )
            for msg in messages
        ]
