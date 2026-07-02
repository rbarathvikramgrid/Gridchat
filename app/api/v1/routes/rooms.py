from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_db, get_current_user
from app.models.user import User
from app.schemas.room import RoomCreate, RoomRead, RoomMemberRead
from app.services.room_service import RoomService

router = APIRouter(prefix="/rooms", tags=["Rooms"])


@router.post("", response_model=RoomRead, status_code=status.HTTP_201_CREATED)
async def create_room(
    room_data: RoomCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RoomRead:
    service = RoomService(db)
    return await service.create_room(room_data, creator_id=current_user.id)


@router.get("", response_model=list[RoomRead])
async def list_my_rooms(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[RoomRead]:
    service = RoomService(db)
    return await service.get_user_rooms(user_id=current_user.id)


@router.get("/{room_id}/members", response_model=list[RoomMemberRead])
async def get_room_members(
    room_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[RoomMemberRead]:
    service = RoomService(db)
    return await service.get_room_members(room_id=room_id, requesting_user_id=current_user.id)


@router.delete("/{room_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_room(
    room_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    service = RoomService(db)
    await service.delete_room(room_id=room_id, requesting_user_id=current_user.id)


@router.post("/{room_id}/read", status_code=status.HTTP_204_NO_CONTENT)
async def mark_room_read(
    room_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    service = RoomService(db)
    await service.mark_room_read(room_id=room_id, user_id=current_user.id)


@router.post("/{room_id}/members", status_code=status.HTTP_204_NO_CONTENT)
async def add_member_to_room(
    room_id: int,
    user_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    service = RoomService(db)
    await service.add_member(
        room_id=room_id,
        user_id=user_id,
        requesting_user_id=current_user.id,
    )
