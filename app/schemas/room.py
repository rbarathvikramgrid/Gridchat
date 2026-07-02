from datetime import datetime
from pydantic import BaseModel, Field


class RoomCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    is_group: bool = False


class RoomRead(BaseModel):
    id: int
    name: str
    is_group: bool
    created_at: datetime
    member_count: int = 0
    unread_count: int = 0

    model_config = {"from_attributes": True}


class RoomMemberRead(BaseModel):
    id: int
    username: str
    email: str
    is_active: bool
    role: str = "member"

    model_config = {"from_attributes": True}
