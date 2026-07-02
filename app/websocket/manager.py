import json
import logging
from collections import defaultdict

from fastapi import WebSocket

logger = logging.getLogger(__name__)


class ConnectionManager:
    def __init__(self):
        self.rooms: dict[int, list[WebSocket]] = defaultdict(list)
        self.user_connections: dict[int, WebSocket] = {}

    async def connect(self, websocket: WebSocket, room_id: int, user_id: int) -> None:
        self.rooms[room_id].append(websocket)
        self.user_connections[user_id] = websocket

        connection_count = len(self.rooms[room_id])
        logger.info(
            f"User {user_id} connected to room {room_id}. "
            f"Room now has {connection_count} connection(s)."
        )

    def disconnect(self, websocket: WebSocket, room_id: int, user_id: int) -> None:
        if websocket in self.rooms[room_id]:
            self.rooms[room_id].remove(websocket)

        if not self.rooms[room_id]:
            del self.rooms[room_id]

        if self.user_connections.get(user_id) == websocket:
            del self.user_connections[user_id]

        logger.info(f"User {user_id} disconnected from room {room_id}")

    async def broadcast_to_room(self, room_id: int, message: dict) -> None:
        message_text = json.dumps(message, default=str)

        dead_connections = []

        for connection in self.rooms.get(room_id, []):
            try:
                await connection.send_text(message_text)
            except Exception as e:
                logger.warning(f"Failed to send to connection in room {room_id}: {e}")
                dead_connections.append(connection)

        for dead in dead_connections:
            if dead in self.rooms.get(room_id, []):
                self.rooms[room_id].remove(dead)

    async def broadcast_concurrent(self, room_id: int, message: dict) -> None:
        import asyncio

        message_text = json.dumps(message, default=str)
        connections = self.rooms.get(room_id, [])

        if not connections:
            return

        send_tasks = [conn.send_text(message_text) for conn in connections]

        results = await asyncio.gather(*send_tasks, return_exceptions=True)

        for conn, result in zip(connections, results):
            if isinstance(result, Exception):
                logger.warning(f"Concurrent broadcast failed for one connection: {result}")

    async def send_to_user(self, user_id: int, message: dict) -> bool:
        ws = self.user_connections.get(user_id)
        if ws is None:
            return False

        try:
            await ws.send_text(json.dumps(message, default=str))
            return True
        except Exception as e:
            logger.warning(f"Failed to send direct message to user {user_id}: {e}")
            return False

    def get_room_user_count(self, room_id: int) -> int:
        return len(self.rooms.get(room_id, []))

    def get_connected_users(self) -> list[int]:
        return list(self.user_connections.keys())


manager = ConnectionManager()
