from fastapi import APIRouter, Depends, Query, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_db, get_current_user
from app.models.user import User
from app.schemas.message import MessageRead
from app.services.message_service import MessageService
from app.websocket.manager import manager

router = APIRouter(prefix="/messages", tags=["Messages"])


@router.get("/rooms/{room_id}", response_model=list[MessageRead])
async def get_room_messages(
    room_id: int,
    limit: int = Query(default=50, ge=1, le=100),
    before_id: int | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[MessageRead]:
    service = MessageService(db)
    return await service.get_room_messages(
        room_id=room_id,
        user_id=current_user.id,
        limit=limit,
        before_id=before_id,
    )


@router.get("/search", response_model=list[MessageRead])
async def search_messages(
    room_id: int = Query(...),
    q: str = Query(..., min_length=1),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[MessageRead]:
    service = MessageService(db)
    return await service.search_messages(room_id=room_id, user_id=current_user.id, query=q)


@router.delete("/{message_id}", status_code=204)
async def delete_message(
    message_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    service = MessageService(db)
    deleted = await service.delete_message(message_id=message_id, user_id=current_user.id)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Message not found")
    from app.schemas.message import WebSocketEvent
    from sqlalchemy import select
    from app.models.message import Message
    result = await db.execute(select(Message).where(Message.id == message_id))
    msg = result.scalar_one_or_none()
    if msg:
        await manager.broadcast_to_room(
            msg.room_id,
            WebSocketEvent(event="message.deleted", message_id=message_id, room_id=msg.room_id).model_dump(),
        )


@router.delete("/{message_id}/me", status_code=204)
async def delete_message_for_me(
    message_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    service = MessageService(db)
    await service.delete_message_for_me(message_id=message_id, user_id=current_user.id)
