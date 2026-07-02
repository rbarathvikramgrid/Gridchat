# Import all models here so Alembic can discover them via Base.metadata
# When alembic runs autogenerate, it imports this module and finds all tables.
from app.models.user import User
from app.models.room import Room, RoomMember
from app.models.message import Message

__all__ = ["User", "Room", "RoomMember", "Message"]
