from datetime import datetime
from pydantic import BaseModel, Field


class MessageCreate(BaseModel):
    content: str = Field(min_length=1, max_length=4000)
    room_id: int


class MessageRead(BaseModel):
    id: int
    content: str
    room_id: int
    sender_id: int | None
    sender_username: str | None = None
    is_deleted: bool
    read_at: datetime | None
    created_at: datetime

    model_config = {"from_attributes": True}


class WebSocketMessage(BaseModel):
    event: str
    room_id: int | None = None
    content: str | None = None
    message_id: int | None = None


class WebSocketEvent(BaseModel):
    event: str
    message_id: int | None = None
    room_id: int | None = None
    content: str | None = None
    sender_id: int | None = None
    sender_username: str | None = None
    created_at: str | None = None
