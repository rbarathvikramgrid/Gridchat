"""
test_schemas.py — Unit tests for Pydantic validation schemas.

Pydantic schemas are the FIRST line of defense against bad input.
These tests verify that:
  - Valid input passes through correctly
  - Invalid input raises ValidationError (which FastAPI converts to 422)
  - Field constraints (min_length, max_length, email format) are enforced
  - Custom validators run correctly
"""

import pytest
from pydantic import ValidationError

from app.schemas.user import UserCreate, UserRead
from app.schemas.message import MessageCreate, WebSocketMessage
from app.schemas.room import RoomCreate


class TestUserCreateSchema:

    def test_valid_user_data_passes(self):
        """Valid data creates UserCreate without error."""
        user = UserCreate(
            email="barath@gridynamics.com",
            username="barath",
            password="securepassword123",
        )
        assert user.email == "barath@gridynamics.com"
        assert user.username == "barath"  # validator lowercases it

    def test_invalid_email_raises(self):
        """EmailStr validation rejects malformed emails."""
        with pytest.raises(ValidationError) as exc_info:
            UserCreate(email="not-an-email", username="user", password="pass12345")
        # The error should mention "email" field
        assert "email" in str(exc_info.value).lower()

    def test_password_too_short_raises(self):
        """Password minimum length is 8 characters."""
        with pytest.raises(ValidationError):
            UserCreate(email="a@b.com", username="user", password="short")

    def test_username_too_short_raises(self):
        """Username minimum length is 2 characters."""
        with pytest.raises(ValidationError):
            UserCreate(email="a@b.com", username="x", password="password123")

    def test_username_normalized_to_lowercase(self):
        """
        Custom validator lowercases the username.
        WHY: "Barath" and "barath" should be the same username — prevent duplicates
        where case differs. Always normalize before comparing/storing.
        """
        user = UserCreate(email="a@b.com", username="BARATH", password="password123")
        assert user.username == "barath"

    def test_username_with_special_chars_raises(self):
        """Username with special chars (not alphanumeric/_/-) should fail."""
        with pytest.raises(ValidationError):
            UserCreate(email="a@b.com", username="user@name!", password="password123")

    def test_username_with_underscore_passes(self):
        """Underscores are allowed in usernames."""
        user = UserCreate(email="a@b.com", username="user_name", password="password123")
        assert user.username == "user_name"


class TestMessageCreateSchema:

    def test_valid_message_passes(self):
        msg = MessageCreate(content="Hello, GridChat!", room_id=1)
        assert msg.content == "Hello, GridChat!"
        assert msg.room_id == 1

    def test_empty_content_raises(self):
        """Messages must have at least 1 character of content."""
        with pytest.raises(ValidationError):
            MessageCreate(content="", room_id=1)

    def test_content_too_long_raises(self):
        """Messages are capped at 4000 characters."""
        with pytest.raises(ValidationError):
            MessageCreate(content="x" * 4001, room_id=1)

    def test_content_at_max_length_passes(self):
        """Exactly 4000 characters should pass."""
        msg = MessageCreate(content="x" * 4000, room_id=1)
        assert len(msg.content) == 4000


class TestWebSocketMessageSchema:

    def test_valid_send_event(self):
        msg = WebSocketMessage(event="message.send", room_id=5, content="hi")
        assert msg.event == "message.send"
        assert msg.room_id == 5

    def test_ping_event_no_room_needed(self):
        """Ping event doesn't require room_id."""
        msg = WebSocketMessage(event="ping")
        assert msg.event == "ping"
        assert msg.room_id is None

    def test_unknown_event_still_parses(self):
        """
        Pydantic does NOT restrict event field to known values (no Enum).
        Unknown events are routed to 'unknown handler' in the handler.
        WHY not Enum? Easier to add new events without changing schema.
        The routing table in handlers.py is the validation point for event names.
        """
        msg = WebSocketMessage(event="future.event")
        assert msg.event == "future.event"


class TestRoomCreateSchema:

    def test_valid_room(self):
        room = RoomCreate(name="Engineering Team", is_group=True)
        assert room.name == "Engineering Team"
        assert room.is_group is True

    def test_default_is_group_false(self):
        """is_group defaults to False (DM by default)."""
        room = RoomCreate(name="chat")
        assert room.is_group is False

    def test_empty_room_name_raises(self):
        with pytest.raises(ValidationError):
            RoomCreate(name="")

    def test_room_name_too_long_raises(self):
        with pytest.raises(ValidationError):
            RoomCreate(name="x" * 101)
