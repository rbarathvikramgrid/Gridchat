"""
test_chat_flow.py — Functional (E2E) tests for the complete chat user journey.

FUNCTIONAL TESTS:
  Tests the complete user journey from the OUTSIDE — exactly as a real user
  (or front-end client) would experience the system.

  These tests:
  ✓ Register a new user (HTTP)
  ✓ Login (HTTP)
  ✓ Create a room (HTTP)
  ✓ Connect to WebSocket
  ✓ Send a message (WebSocket)
  ✓ Receive it on another user's WebSocket
  ✓ Check message history (HTTP)
  ✓ Delete a message (HTTP)

  They are SLOW compared to unit/integration tests because they exercise
  the entire stack. Run separately: pytest -m functional

HOW FASTAPI WEBSOCKET TESTING WORKS:
  AsyncClient cannot test WebSocket natively (HTTP-only).
  We use FastAPI's built-in TestClient with WebSocket support, but since
  our app is async, we use httpx's WebSocket support via the ASGI transport.

  For simplicity in testing, we test the WS logic by directly calling
  the manager's methods. For a real E2E WS test you'd need a running server.
  This demonstrates the flow that would happen in production.
"""

import pytest
import json
from unittest.mock import AsyncMock, patch

from app.websocket.manager import ConnectionManager
from app.models.room import Room, RoomMember
from app.models.message import Message


@pytest.mark.functional
class TestCompleteRegistrationFlow:
    """
    Test the full user onboarding flow: register → verify token → access protected route.
    This is a functional test because it tests a USER STORY, not a single endpoint.
    """

    @pytest.mark.asyncio
    async def test_full_registration_and_login_cycle(self, async_client):
        """
        User story: "As a new user, I register, then use my token to access my profile."
        Tests: Registration → Token issuance → Authenticated request → Correct response
        """
        # Step 1: Register
        reg_resp = await async_client.post(
            "/api/v1/auth/register",
            json={
                "email": "flow_test@gridchat.com",
                "username": "flowtest",
                "password": "mypassword123",
            },
        )
        assert reg_resp.status_code == 201, f"Registration failed: {reg_resp.json()}"
        token = reg_resp.json()["access_token"]
        user_id = reg_resp.json()["user"]["id"]

        # Step 2: Use token to access profile
        me_resp = await async_client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert me_resp.status_code == 200
        assert me_resp.json()["id"] == user_id

        # Step 3: Login with credentials (separate token flow)
        login_resp = await async_client.post(
            "/api/v1/auth/login",
            data={"username": "flow_test@gridchat.com", "password": "mypassword123"},
        )
        assert login_resp.status_code == 200
        login_token = login_resp.json()["access_token"]

        # Step 4: Login token also works
        me_resp2 = await async_client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {login_token}"},
        )
        assert me_resp2.status_code == 200


@pytest.mark.functional
class TestChatRoomFlow:
    """
    Test the full room management flow: create room → add member → exchange messages.
    """

    @pytest.mark.asyncio
    async def test_create_room_and_retrieve_messages(
        self, async_client, auth_headers, auth_headers2, test_user, test_user2, test_db
    ):
        """
        User story:
          1. User 1 creates a room
          2. User 1 adds User 2 to the room
          3. Messages are added to the room (simulating WS sends)
          4. Both users can retrieve the message history via REST
        """
        # Step 1: Create room
        create_resp = await async_client.post(
            "/api/v1/rooms",
            json={"name": "GridTeam", "is_group": True},
            headers=auth_headers,
        )
        assert create_resp.status_code == 201
        room_id = create_resp.json()["id"]

        # Step 2: Add user 2 to room
        add_resp = await async_client.post(
            f"/api/v1/rooms/{room_id}/members",
            params={"user_id": test_user2.id},
            headers=auth_headers,
        )
        assert add_resp.status_code == 204

        # Step 3: Insert messages directly (simulates what WS handler does)
        for i in range(3):
            msg = Message(
                content=f"Message {i} from user1",
                sender_id=test_user.id,
                room_id=room_id,
            )
            test_db.add(msg)
        await test_db.flush()

        # Step 4: User 1 retrieves history
        hist_resp1 = await async_client.get(
            f"/api/v1/messages/rooms/{room_id}",
            headers=auth_headers,
        )
        assert hist_resp1.status_code == 200
        assert len(hist_resp1.json()) == 3

        # Step 5: User 2 also retrieves history (they are a member now)
        hist_resp2 = await async_client.get(
            f"/api/v1/messages/rooms/{room_id}",
            headers=auth_headers2,
        )
        assert hist_resp2.status_code == 200
        assert len(hist_resp2.json()) == 3


@pytest.mark.functional
class TestWebSocketManagerFlow:
    """
    Functional tests for WebSocket connection manager behavior.
    These test the CONNECTION MANAGER logic end-to-end (connect → broadcast → disconnect).
    We use mock WebSockets since we can't run a full server in unit/functional tests.
    """

    @pytest.mark.asyncio
    async def test_two_users_in_room_both_receive_broadcast(self):
        """
        Functional scenario: Two users connect to a room. One sends a message.
        Both users should receive it (including the sender — "echo" behavior).
        """
        manager = ConnectionManager()
        ws1 = AsyncMock()
        ws2 = AsyncMock()
        ws1.accept = AsyncMock()
        ws2.accept = AsyncMock()

        # Both connect to room 1
        await manager.connect(ws1, room_id=1, user_id=100)
        await manager.connect(ws2, room_id=1, user_id=200)

        # Broadcast a message (as if user 100 sent a message)
        await manager.broadcast_to_room(1, {
            "event": "message.new",
            "content": "Hello everyone",
            "sender_id": 100,
        })

        # Both should have received the broadcast
        ws1.send_text.assert_called_once()
        ws2.send_text.assert_called_once()

        # Verify the content
        sent1 = json.loads(ws1.send_text.call_args[0][0])
        assert sent1["event"] == "message.new"
        assert sent1["content"] == "Hello everyone"

    @pytest.mark.asyncio
    async def test_user_disconnect_cleans_up_room(self):
        """
        When a user disconnects, subsequent broadcasts to the room
        should only reach remaining users.
        """
        manager = ConnectionManager()
        ws1 = AsyncMock()
        ws2 = AsyncMock()
        ws1.accept = AsyncMock()
        ws2.accept = AsyncMock()

        await manager.connect(ws1, room_id=1, user_id=100)
        await manager.connect(ws2, room_id=1, user_id=200)

        # User 100 disconnects
        manager.disconnect(ws1, room_id=1, user_id=100)

        # Now broadcast
        await manager.broadcast_to_room(1, {"event": "message.new", "content": "still here"})

        # Only ws2 should receive it (ws1 is disconnected)
        ws2.send_text.assert_called_once()
        ws1.send_text.assert_not_called()

    @pytest.mark.asyncio
    async def test_typing_indicator_broadcasts_without_db(self):
        """
        Typing indicators are transient — they should broadcast immediately
        without any DB write. Test that typing works with just the manager.
        """
        manager = ConnectionManager()
        ws1 = AsyncMock()
        ws2 = AsyncMock()
        ws1.accept = AsyncMock()
        ws2.accept = AsyncMock()

        await manager.connect(ws1, room_id=1, user_id=1)
        await manager.connect(ws2, room_id=1, user_id=2)

        # Typing event (no DB interaction)
        await manager.broadcast_to_room(1, {
            "event": "user.typing",
            "sender_id": 1,
            "sender_username": "alice",
        })

        # Both users see the typing indicator
        ws2.send_text.assert_called_once()
        typing_event = json.loads(ws2.send_text.call_args[0][0])
        assert typing_event["event"] == "user.typing"
        assert typing_event["sender_username"] == "alice"


@pytest.mark.functional
class TestMessageDeleteFlow:
    """
    Full delete-message flow: send → confirm in history → delete → confirm excluded.
    """

    @pytest.mark.asyncio
    async def test_delete_message_end_to_end(
        self, async_client, auth_headers, test_db, test_user
    ):
        """
        1. Insert a message
        2. Verify it appears in history
        3. Delete it via REST
        4. Verify it no longer appears in history
        """
        # Setup: room with membership
        room = Room(name="DeleteTest", is_group=False)
        test_db.add(room)
        await test_db.flush()

        membership = RoomMember(user_id=test_user.id, room_id=room.id)
        test_db.add(membership)

        msg = Message(content="I will be deleted", sender_id=test_user.id, room_id=room.id)
        test_db.add(msg)
        await test_db.flush()

        # Step 1: Verify message appears in history
        hist_before = await async_client.get(
            f"/api/v1/messages/rooms/{room.id}",
            headers=auth_headers,
        )
        ids_before = [m["id"] for m in hist_before.json()]
        assert msg.id in ids_before

        # Step 2: Delete the message
        del_resp = await async_client.delete(
            f"/api/v1/messages/{msg.id}",
            headers=auth_headers,
        )
        assert del_resp.status_code == 204

        # Step 3: Verify message no longer appears in history
        hist_after = await async_client.get(
            f"/api/v1/messages/rooms/{room.id}",
            headers=auth_headers,
        )
        ids_after = [m["id"] for m in hist_after.json()]
        assert msg.id not in ids_after
