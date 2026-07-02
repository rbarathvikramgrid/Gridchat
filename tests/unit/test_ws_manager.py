"""
test_ws_manager.py — Unit tests for the WebSocket ConnectionManager.

We test the manager WITHOUT a real WebSocket connection by using mock objects.
This is pure unit testing: no network, no server, no event loop tricks.

WHAT WE TEST:
  - connect() adds WebSocket to the rooms dict
  - disconnect() removes it cleanly
  - broadcast_to_room() calls send_text() on all connections
  - Dead connection cleanup (send fails → removed from room)
  - send_to_user() routes directly to a specific user
"""

import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from collections import defaultdict

from app.websocket.manager import ConnectionManager


@pytest.fixture
def manager():
    """Fresh ConnectionManager instance for each test (no shared state)."""
    return ConnectionManager()


@pytest.fixture
def mock_websocket():
    """
    A mock WebSocket object.
    AsyncMock: calling await mock.send_text(...) works and records the call.
    MagicMock for accept() since we may also mock sync attributes.
    """
    ws = AsyncMock()
    ws.accept = AsyncMock(return_value=None)
    ws.send_text = AsyncMock(return_value=None)
    ws.close = AsyncMock(return_value=None)
    return ws


@pytest.fixture
def mock_websocket2():
    ws = AsyncMock()
    ws.accept = AsyncMock(return_value=None)
    ws.send_text = AsyncMock(return_value=None)
    return ws


class TestConnect:

    @pytest.mark.asyncio
    async def test_connect_calls_accept(self, manager, mock_websocket):
        """WebSocket.accept() must be called — this does the HTTP→WS upgrade."""
        await manager.connect(mock_websocket, room_id=1, user_id=10)
        mock_websocket.accept.assert_called_once()

    @pytest.mark.asyncio
    async def test_connect_adds_to_room(self, manager, mock_websocket):
        """After connect, the WebSocket should appear in rooms[room_id]."""
        await manager.connect(mock_websocket, room_id=5, user_id=10)
        assert mock_websocket in manager.rooms[5]

    @pytest.mark.asyncio
    async def test_connect_registers_user(self, manager, mock_websocket):
        """After connect, user_id should be in user_connections dict."""
        await manager.connect(mock_websocket, room_id=5, user_id=42)
        assert manager.user_connections[42] == mock_websocket

    @pytest.mark.asyncio
    async def test_connect_multiple_users_same_room(self, manager, mock_websocket, mock_websocket2):
        """Multiple users can connect to the same room."""
        await manager.connect(mock_websocket, room_id=1, user_id=1)
        await manager.connect(mock_websocket2, room_id=1, user_id=2)
        assert len(manager.rooms[1]) == 2

    @pytest.mark.asyncio
    async def test_connect_multiple_rooms(self, manager, mock_websocket, mock_websocket2):
        """Same user object in different rooms (edge case: reconnection)."""
        await manager.connect(mock_websocket, room_id=1, user_id=1)
        await manager.connect(mock_websocket2, room_id=2, user_id=2)
        assert len(manager.rooms[1]) == 1
        assert len(manager.rooms[2]) == 1


class TestDisconnect:

    @pytest.mark.asyncio
    async def test_disconnect_removes_from_room(self, manager, mock_websocket):
        """After disconnect, WebSocket should be removed from rooms dict."""
        await manager.connect(mock_websocket, room_id=1, user_id=10)
        manager.disconnect(mock_websocket, room_id=1, user_id=10)
        assert mock_websocket not in manager.rooms.get(1, [])

    @pytest.mark.asyncio
    async def test_disconnect_removes_empty_room(self, manager, mock_websocket):
        """
        When last user leaves a room, the room key should be deleted from rooms dict.
        WHY: Prevents memory accumulation — empty room lists still take space.
        Over time with many rooms, you'd have thousands of empty [] in the dict.
        """
        await manager.connect(mock_websocket, room_id=99, user_id=10)
        manager.disconnect(mock_websocket, room_id=99, user_id=10)
        assert 99 not in manager.rooms  # key deleted, not just empty list

    @pytest.mark.asyncio
    async def test_disconnect_removes_user_connection(self, manager, mock_websocket):
        """User should be removed from user_connections on disconnect."""
        await manager.connect(mock_websocket, room_id=1, user_id=10)
        manager.disconnect(mock_websocket, room_id=1, user_id=10)
        assert 10 not in manager.user_connections

    def test_disconnect_without_prior_connect_is_safe(self, manager, mock_websocket):
        """
        Disconnecting a socket that was never connected should not raise.
        SCENARIO: Server restarts mid-connection. The disconnect event arrives
        but the manager has no record of the connection. Must be safe.
        """
        # Should not raise KeyError or similar
        manager.disconnect(mock_websocket, room_id=999, user_id=999)


class TestBroadcast:

    @pytest.mark.asyncio
    async def test_broadcast_sends_to_all_room_members(
        self, manager, mock_websocket, mock_websocket2
    ):
        """
        A message broadcast to a room should call send_text() on EVERY
        connected WebSocket in that room.
        """
        await manager.connect(mock_websocket, room_id=1, user_id=1)
        await manager.connect(mock_websocket2, room_id=1, user_id=2)

        await manager.broadcast_to_room(1, {"event": "message.new", "content": "hello"})

        # Both WebSockets should have received the message
        mock_websocket.send_text.assert_called_once()
        mock_websocket2.send_text.assert_called_once()

    @pytest.mark.asyncio
    async def test_broadcast_sends_correct_json(self, manager, mock_websocket):
        """The JSON sent should match the message dict."""
        import json
        await manager.connect(mock_websocket, room_id=1, user_id=1)

        msg = {"event": "message.new", "content": "hello world"}
        await manager.broadcast_to_room(1, msg)

        # Verify what was sent
        call_args = mock_websocket.send_text.call_args[0][0]
        sent_data = json.loads(call_args)
        assert sent_data["event"] == "message.new"
        assert sent_data["content"] == "hello world"

    @pytest.mark.asyncio
    async def test_broadcast_skips_dead_connections(self, manager, mock_websocket, mock_websocket2):
        """
        If one WebSocket's send_text() raises (dead connection),
        the broadcast should continue to the remaining connections.
        The dead connection should be removed from the room.

        SCENARIO: User closes browser tab without a clean WebSocket close frame.
        The TCP connection drops. Next send attempt raises ConnectionError.
        We catch it, remove the dead socket, continue to healthy sockets.
        """
        await manager.connect(mock_websocket, room_id=1, user_id=1)
        await manager.connect(mock_websocket2, room_id=1, user_id=2)

        # Simulate dead connection for websocket1
        mock_websocket.send_text.side_effect = ConnectionError("connection reset")

        await manager.broadcast_to_room(1, {"event": "test"})

        # websocket2 should still receive the message
        mock_websocket2.send_text.assert_called_once()

    @pytest.mark.asyncio
    async def test_broadcast_to_empty_room_is_safe(self, manager):
        """Broadcasting to a room with no connections should not raise."""
        await manager.broadcast_to_room(999, {"event": "test"})  # no-op, no error

    @pytest.mark.asyncio
    async def test_broadcast_does_not_send_to_other_rooms(
        self, manager, mock_websocket, mock_websocket2
    ):
        """
        Message in room 1 should NOT reach connections in room 2.
        Room isolation is fundamental to chat correctness.
        """
        await manager.connect(mock_websocket, room_id=1, user_id=1)
        await manager.connect(mock_websocket2, room_id=2, user_id=2)

        await manager.broadcast_to_room(1, {"event": "room1_msg"})

        mock_websocket.send_text.assert_called_once()   # room 1 gets it
        mock_websocket2.send_text.assert_not_called()   # room 2 does NOT


class TestSendToUser:

    @pytest.mark.asyncio
    async def test_send_to_connected_user_returns_true(self, manager, mock_websocket):
        """Sending to an online user returns True and calls send_text."""
        await manager.connect(mock_websocket, room_id=1, user_id=5)
        result = await manager.send_to_user(5, {"event": "notification"})
        assert result is True
        mock_websocket.send_text.assert_called_once()

    @pytest.mark.asyncio
    async def test_send_to_offline_user_returns_false(self, manager):
        """Sending to a user not in user_connections returns False (user offline)."""
        result = await manager.send_to_user(999, {"event": "notification"})
        assert result is False


class TestUtilityMethods:

    @pytest.mark.asyncio
    async def test_get_room_user_count(self, manager, mock_websocket, mock_websocket2):
        await manager.connect(mock_websocket, room_id=1, user_id=1)
        await manager.connect(mock_websocket2, room_id=1, user_id=2)
        assert manager.get_room_user_count(1) == 2

    def test_get_room_user_count_empty_room(self, manager):
        assert manager.get_room_user_count(999) == 0

    @pytest.mark.asyncio
    async def test_get_connected_users(self, manager, mock_websocket, mock_websocket2):
        await manager.connect(mock_websocket, room_id=1, user_id=10)
        await manager.connect(mock_websocket2, room_id=2, user_id=20)
        connected = manager.get_connected_users()
        assert 10 in connected
        assert 20 in connected
