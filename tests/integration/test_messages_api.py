"""
test_messages_api.py — Integration tests for message REST API.

These tests cover the REST (non-WebSocket) message endpoints:
  - GET /messages/rooms/{id} — history retrieval with pagination
  - DELETE /messages/{id} — soft delete

WebSocket message sending is tested in tests/functional/test_chat_flow.py
"""

import pytest
from app.models.message import Message
from app.models.room import Room, RoomMember


async def _setup_room_with_messages(db, user, count: int = 5) -> tuple[int, list[int]]:
    """
    Helper: creates a room with `count` messages, returns (room_id, message_ids).
    Directly inserts into DB (no HTTP) for speed — we're testing the GET endpoint,
    not the insert path.
    """
    room = Room(name="TestRoom", is_group=False)
    db.add(room)
    await db.flush()

    membership = RoomMember(user_id=user.id, room_id=room.id)
    db.add(membership)
    await db.flush()

    message_ids = []
    for i in range(count):
        msg = Message(content=f"Message {i}", sender_id=user.id, room_id=room.id)
        db.add(msg)
        await db.flush()
        message_ids.append(msg.id)

    return room.id, message_ids


@pytest.mark.integration
class TestGetMessages:

    @pytest.mark.asyncio
    async def test_get_messages_returns_history(
        self, async_client, auth_headers, test_db, test_user
    ):
        """Member can retrieve message history for their room."""
        room_id, _ = await _setup_room_with_messages(test_db, test_user, count=3)

        response = await async_client.get(
            f"/api/v1/messages/rooms/{room_id}",
            headers=auth_headers,
        )
        assert response.status_code == 200
        messages = response.json()
        assert len(messages) == 3

    @pytest.mark.asyncio
    async def test_get_messages_respects_limit(
        self, async_client, auth_headers, test_db, test_user
    ):
        """limit query param caps the number of messages returned."""
        room_id, _ = await _setup_room_with_messages(test_db, test_user, count=10)

        response = await async_client.get(
            f"/api/v1/messages/rooms/{room_id}",
            params={"limit": 3},
            headers=auth_headers,
        )
        assert response.status_code == 200
        assert len(response.json()) == 3

    @pytest.mark.asyncio
    async def test_get_messages_cursor_pagination(
        self, async_client, auth_headers, test_db, test_user
    ):
        """
        Cursor pagination: before_id returns only messages older than the cursor.
        Simulates "load older messages" behavior in a chat UI.

        Step 1: Load first page (newest 3)
        Step 2: Use the oldest ID from step 1 as before_id
        Step 3: Should get messages OLDER than that cursor
        """
        room_id, msg_ids = await _setup_room_with_messages(test_db, test_user, count=6)

        # First page: 3 newest messages
        first_page = await async_client.get(
            f"/api/v1/messages/rooms/{room_id}",
            params={"limit": 3},
            headers=auth_headers,
        )
        first_ids = {m["id"] for m in first_page.json()}
        oldest_in_first = min(first_ids)

        # Second page: messages BEFORE the oldest in first page
        second_page = await async_client.get(
            f"/api/v1/messages/rooms/{room_id}",
            params={"limit": 3, "before_id": oldest_in_first},
            headers=auth_headers,
        )
        second_ids = {m["id"] for m in second_page.json()}

        # No overlap between pages
        assert len(first_ids & second_ids) == 0
        # All second page IDs must be less than cursor
        assert all(mid < oldest_in_first for mid in second_ids)

    @pytest.mark.asyncio
    async def test_non_member_cannot_read_messages(
        self, async_client, auth_headers2, test_db, test_user
    ):
        """
        A user who is NOT a room member cannot read its messages.
        403 Forbidden (not 404 — we don't hide room existence, just deny access).
        """
        room_id, _ = await _setup_room_with_messages(test_db, test_user, count=2)

        # auth_headers2 is for test_user2 who is NOT in this room
        response = await async_client.get(
            f"/api/v1/messages/rooms/{room_id}",
            headers=auth_headers2,
        )
        assert response.status_code == 403

    @pytest.mark.asyncio
    async def test_deleted_messages_excluded(
        self, async_client, auth_headers, test_db, test_user
    ):
        """Soft-deleted messages should not appear in history."""
        room_id, msg_ids = await _setup_room_with_messages(test_db, test_user, count=3)

        # Soft-delete the first message directly in DB
        from sqlalchemy import select
        result = await test_db.execute(
            select(Message).where(Message.id == msg_ids[0])
        )
        msg = result.scalar_one()
        msg.is_deleted = True
        test_db.add(msg)
        await test_db.flush()

        response = await async_client.get(
            f"/api/v1/messages/rooms/{room_id}",
            headers=auth_headers,
        )
        returned_ids = [m["id"] for m in response.json()]
        assert msg_ids[0] not in returned_ids  # deleted message excluded


@pytest.mark.integration
class TestDeleteMessage:

    @pytest.mark.asyncio
    async def test_sender_can_delete_own_message(
        self, async_client, auth_headers, test_db, test_user
    ):
        """Message sender can soft-delete their own message."""
        room_id, msg_ids = await _setup_room_with_messages(test_db, test_user, count=1)
        msg_id = msg_ids[0]

        response = await async_client.delete(
            f"/api/v1/messages/{msg_id}",
            headers=auth_headers,
        )
        assert response.status_code == 204

        # Verify it's soft-deleted in DB (not actually removed)
        from sqlalchemy import select
        result = await test_db.execute(select(Message).where(Message.id == msg_id))
        msg = result.scalar_one()
        assert msg.is_deleted is True  # row still exists
        assert msg.content == "[This message was deleted]"

    @pytest.mark.asyncio
    async def test_non_sender_cannot_delete(
        self, async_client, auth_headers2, test_db, test_user
    ):
        """
        User 2 cannot delete User 1's message.
        Authorization check: even if user 2 is in the same room, they can't
        delete other people's messages.
        """
        room_id, msg_ids = await _setup_room_with_messages(test_db, test_user, count=1)

        response = await async_client.delete(
            f"/api/v1/messages/{msg_ids[0]}",
            headers=auth_headers2,  # user 2's token
        )
        # 403 Forbidden (user exists, message exists, but not their message)
        assert response.status_code == 403
