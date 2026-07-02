import json
import logging
from datetime import datetime, timezone

from fastapi import WebSocket, WebSocketDisconnect

from app.db.session import AsyncSessionLocal
from app.models.user import User
from app.schemas.message import WebSocketMessage, WebSocketEvent
from app.websocket.manager import manager

logger = logging.getLogger(__name__)


async def handle_websocket_connection(
    websocket: WebSocket,
    room_id: int,
    current_user: User,
) -> None:
    await manager.connect(websocket, room_id=room_id, user_id=current_user.id)

    await manager.broadcast_to_room(
        room_id,
        WebSocketEvent(
            event="user.joined",
            room_id=room_id,
            sender_id=current_user.id,
            sender_username=current_user.username,
        ).model_dump(),
    )

    try:
        while True:
            raw_data = await websocket.receive_text()
            await _route_event(raw_data, room_id, current_user)

    except WebSocketDisconnect:
        logger.info(f"User {current_user.id} disconnected from room {room_id}")
    except Exception as e:
        logger.error(f"WebSocket error for user {current_user.id}: {e}")
    finally:
        manager.disconnect(websocket, room_id=room_id, user_id=current_user.id)

        await manager.broadcast_to_room(
            room_id,
            WebSocketEvent(
                event="user.left",
                room_id=room_id,
                sender_id=current_user.id,
                sender_username=current_user.username,
            ).model_dump(),
        )


async def _route_event(
    raw_data: str,
    room_id: int,
    current_user: User,
) -> None:
    try:
        data = json.loads(raw_data)
        message = WebSocketMessage(**data)
    except (json.JSONDecodeError, ValueError) as e:
        logger.warning(f"Invalid WS message from user {current_user.id}: {e}")
        return

    handlers = {
        "message.send": _handle_send_message,
        "message.typing": _handle_typing,
        "message.read": _handle_read_receipt,
        "ping": _handle_ping,
    }

    handler = handlers.get(message.event)
    if handler is None:
        logger.warning(f"Unknown event type: {message.event}")
        return

    await handler(message=message, room_id=room_id, current_user=current_user)


async def _handle_send_message(
    message: WebSocketMessage,
    room_id: int,
    current_user: User,
) -> None:
    if not message.content or not message.content.strip():
        return

    from app.models.message import Message
    from app.models.room import RoomMember
    from sqlalchemy import select

    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(RoomMember).where(
                RoomMember.user_id == current_user.id,
                RoomMember.room_id == room_id,
            )
        )
        if result.scalar_one_or_none() is None:
            logger.warning(f"User {current_user.id} sent message to room {room_id} without membership")
            return

        db_message = Message(
            content=message.content.strip(),
            sender_id=current_user.id,
            room_id=room_id,
        )
        db.add(db_message)
        await db.flush()
        msg_id = db_message.id
        await db.commit()

    await manager.broadcast_to_room(
        room_id,
        WebSocketEvent(
            event="message.new",
            message_id=msg_id,
            room_id=room_id,
            content=message.content.strip(),
            sender_id=current_user.id,
            sender_username=current_user.username,
            created_at=datetime.now(timezone.utc).isoformat(),
        ).model_dump(),
    )

    logger.debug(f"Message {msg_id} sent by user {current_user.id} in room {room_id}")


async def _handle_typing(
    message: WebSocketMessage,
    room_id: int,
    current_user: User,
) -> None:
    await manager.broadcast_to_room(
        room_id,
        WebSocketEvent(
            event="user.typing",
            room_id=room_id,
            sender_id=current_user.id,
            sender_username=current_user.username,
        ).model_dump(),
    )


async def _handle_read_receipt(
    message: WebSocketMessage,
    room_id: int,
    current_user: User,
) -> None:
    if not message.message_id:
        return

    from app.models.message import Message
    from sqlalchemy import select

    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(Message).where(Message.id == message.message_id)
        )
        msg = result.scalar_one_or_none()
        if msg and msg.room_id == room_id:
            msg.read_at = datetime.now(timezone.utc)
            db.add(msg)
            await db.commit()

    await manager.broadcast_to_room(
        room_id,
        WebSocketEvent(
            event="message.read",
            message_id=message.message_id,
            room_id=room_id,
            sender_id=current_user.id,
        ).model_dump(),
    )


async def _handle_ping(
    message: WebSocketMessage,
    room_id: int,
    current_user: User,
) -> None:
    from fastapi import WebSocket as WS
    ws = manager.user_connections.get(current_user.id)
    if ws:
        await ws.send_text('{"event":"pong"}')
