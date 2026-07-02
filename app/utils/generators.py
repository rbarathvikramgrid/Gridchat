from typing import Generator, AsyncGenerator
from datetime import datetime


def chunk_messages(messages: list, chunk_size: int = 50) -> Generator[list, None, None]:
    for i in range(0, len(messages), chunk_size):
        yield messages[i : i + chunk_size]


def message_id_generator(start: int = 1) -> Generator[int, None, None]:
    current = start
    while True:
        yield current
        current += 1


async def stream_room_messages(
    db_session,
    room_id: int,
    batch_size: int = 50
) -> AsyncGenerator[list, None]:
    from sqlalchemy import select
    from app.models.message import Message

    offset = 0
    while True:
        result = await db_session.execute(
            select(Message)
            .where(Message.room_id == room_id, Message.is_deleted == False)
            .order_by(Message.created_at)
            .offset(offset)
            .limit(batch_size)
        )
        batch = result.scalars().all()

        if not batch:
            return

        yield batch
        offset += batch_size


def filter_deleted(messages) -> Generator:
    for msg in messages:
        if not msg.is_deleted:
            yield msg


def format_for_client(messages) -> Generator:
    for msg in messages:
        yield {
            "id": msg.id,
            "content": msg.content,
            "sender_id": msg.sender_id,
            "created_at": msg.created_at.isoformat() if msg.created_at else None,
        }


def process_message_pipeline(raw_messages: list) -> Generator:
    filtered = filter_deleted(raw_messages)
    formatted = format_for_client(filtered)
    return formatted
