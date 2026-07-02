import logging
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, text, delete as sql_delete
from sqlalchemy.orm import selectinload

from app.models.room import Room, RoomMember
from app.models.user import User
from app.schemas.room import RoomCreate, RoomRead, RoomMemberRead
from app.core.exceptions import RoomNotFoundError, NotRoomMemberError
from app.utils.decorators import log_execution

logger = logging.getLogger(__name__)


class RoomService:
    def __init__(self, db: AsyncSession):
        self.db = db

    @log_execution
    async def create_room(self, room_data: RoomCreate, creator_id: int) -> RoomRead:
        room = Room(name=room_data.name, is_group=room_data.is_group)
        self.db.add(room)
        await self.db.flush()

        membership = RoomMember(user_id=creator_id, room_id=room.id, role="admin")
        self.db.add(membership)
        await self.db.flush()

        return RoomRead(
            id=room.id,
            name=room.name,
            is_group=room.is_group,
            created_at=room.created_at,
            member_count=1,
        )

    @log_execution
    async def add_member(self, room_id: int, user_id: int, requesting_user_id: int) -> bool:
        requester_member = await self.db.execute(
            select(RoomMember).where(
                RoomMember.user_id == requesting_user_id,
                RoomMember.room_id == room_id,
            )
        )
        if requester_member.scalar_one_or_none() is None:
            raise NotRoomMemberError()

        user = await self.db.get(User, user_id)
        if user is None:
            raise RoomNotFoundError(room_id)

        existing = await self.db.execute(
            select(RoomMember).where(
                RoomMember.user_id == user_id,
                RoomMember.room_id == room_id,
            )
        )
        if existing.scalar_one_or_none() is not None:
            return True

        membership = RoomMember(user_id=user_id, room_id=room_id)
        self.db.add(membership)
        await self.db.flush()
        return True

    @log_execution
    async def get_room_members(self, room_id: int, requesting_user_id: int) -> list[RoomMemberRead]:
        requester = await self.db.execute(
            select(RoomMember).where(
                RoomMember.room_id == room_id,
                RoomMember.user_id == requesting_user_id,
            )
        )
        if requester.scalar_one_or_none() is None:
            raise NotRoomMemberError()

        result = await self.db.execute(
            select(User, RoomMember.role)
            .join(RoomMember, RoomMember.user_id == User.id)
            .where(RoomMember.room_id == room_id)
            .order_by(RoomMember.role.desc(), User.username)
        )
        return [
            RoomMemberRead(
                id=user.id,
                username=user.username,
                email=user.email,
                is_active=user.is_active,
                role=role,
            )
            for user, role in result.all()
        ]

    @log_execution
    async def delete_room(self, room_id: int, requesting_user_id: int) -> None:
        membership = await self.db.execute(
            select(RoomMember).where(
                RoomMember.room_id == room_id,
                RoomMember.user_id == requesting_user_id,
            )
        )
        member = membership.scalar_one_or_none()
        if member is None:
            raise NotRoomMemberError()
        if member.role != "admin":
            from app.core.exceptions import GridChatException
            from fastapi import status
            raise GridChatException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only admins can delete a room",
            )
        result = await self.db.execute(sql_delete(Room).where(Room.id == room_id))
        if result.rowcount == 0:
            raise RoomNotFoundError(room_id)
        await self.db.flush()

    async def mark_room_read(self, room_id: int, user_id: int) -> None:
        from datetime import datetime, timezone
        result = await self.db.execute(
            select(RoomMember).where(
                RoomMember.room_id == room_id,
                RoomMember.user_id == user_id,
            )
        )
        member = result.scalar_one_or_none()
        if member:
            member.last_read_at = datetime.now(timezone.utc)
            await self.db.flush()

    @log_execution
    async def get_user_rooms(self, user_id: int) -> list[RoomRead]:
        from app.models.message import Message

        member_count_subq = (
            select(func.count(RoomMember.id))
            .where(RoomMember.room_id == Room.id)
            .correlate(Room)
            .scalar_subquery()
        )

        my_membership = RoomMember.__table__.alias("my_membership")

        last_read_subq = (
            select(func.coalesce(
                my_membership.c.last_read_at,
                text("'1970-01-01 00:00:00+00'::timestamptz"),
            ))
            .where(my_membership.c.room_id == Room.id)
            .where(my_membership.c.user_id == user_id)
            .limit(1)
            .scalar_subquery()
        )

        unread_count_subq = (
            select(func.count(Message.id))
            .where(Message.room_id == Room.id)
            .where(Message.is_deleted.is_(False))
            .where(Message.created_at > last_read_subq)
            .correlate(Room)
            .scalar_subquery()
        )

        result = await self.db.execute(
            select(Room, member_count_subq.label("member_count"), unread_count_subq.label("unread_count"))
            .join(RoomMember, RoomMember.room_id == Room.id)
            .where(RoomMember.user_id == user_id)
            .order_by(Room.created_at.desc())
        )

        return [
            RoomRead(
                id=room.id,
                name=room.name,
                is_group=room.is_group,
                created_at=room.created_at,
                member_count=member_count,
                unread_count=unread_count or 0,
            )
            for room, member_count, unread_count in result.all()
        ]
