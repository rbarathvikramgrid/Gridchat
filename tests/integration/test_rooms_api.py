"""
test_rooms_api.py — Integration tests for room management API.
"""

import pytest


@pytest.mark.integration
class TestCreateRoom:

    @pytest.mark.asyncio
    async def test_create_room_returns_201(self, async_client, auth_headers):
        """Authenticated user can create a room."""
        response = await async_client.post(
            "/api/v1/rooms",
            json={"name": "Engineering", "is_group": True},
            headers=auth_headers,
        )
        assert response.status_code == 201
        data = response.json()
        assert data["name"] == "Engineering"
        assert data["is_group"] is True
        assert data["member_count"] == 1  # creator is automatically added

    @pytest.mark.asyncio
    async def test_create_room_unauthenticated_returns_401(self, async_client):
        """Creating a room without auth → 401."""
        response = await async_client.post(
            "/api/v1/rooms",
            json={"name": "ShouldFail"},
        )
        assert response.status_code == 401

    @pytest.mark.asyncio
    async def test_create_room_empty_name_returns_422(self, async_client, auth_headers):
        """Empty room name → Pydantic 422."""
        response = await async_client.post(
            "/api/v1/rooms",
            json={"name": ""},
            headers=auth_headers,
        )
        assert response.status_code == 422


@pytest.mark.integration
class TestListRooms:

    @pytest.mark.asyncio
    async def test_list_rooms_returns_created_rooms(self, async_client, auth_headers):
        """
        After creating a room, GET /rooms should include it.
        This tests the full create → list cycle.
        """
        # Create a room first
        await async_client.post(
            "/api/v1/rooms",
            json={"name": "MyRoom"},
            headers=auth_headers,
        )
        # Now list all rooms for this user
        response = await async_client.get("/api/v1/rooms", headers=auth_headers)
        assert response.status_code == 200
        rooms = response.json()
        assert isinstance(rooms, list)
        room_names = [r["name"] for r in rooms]
        assert "MyRoom" in room_names

    @pytest.mark.asyncio
    async def test_list_rooms_does_not_include_other_users_rooms(
        self, async_client, auth_headers, auth_headers2
    ):
        """
        User A's room list should NOT include rooms where they're not a member.
        Room isolation: even if user B is in a room, user A can't see it.
        """
        # User 2 creates a room — user 1 is NOT a member
        await async_client.post(
            "/api/v1/rooms",
            json={"name": "User2PrivateRoom"},
            headers=auth_headers2,
        )
        # User 1 lists their rooms
        response = await async_client.get("/api/v1/rooms", headers=auth_headers)
        assert response.status_code == 200
        rooms = response.json()
        room_names = [r["name"] for r in rooms]
        assert "User2PrivateRoom" not in room_names


@pytest.mark.integration
class TestAddMember:

    @pytest.mark.asyncio
    async def test_add_member_to_room(self, async_client, auth_headers, auth_headers2, test_user2):
        """
        Existing room member can add another user.
        After adding: both users should see the room in their list.
        """
        # User 1 creates a room
        create_resp = await async_client.post(
            "/api/v1/rooms",
            json={"name": "TeamRoom"},
            headers=auth_headers,
        )
        room_id = create_resp.json()["id"]

        # User 1 adds User 2
        add_resp = await async_client.post(
            f"/api/v1/rooms/{room_id}/members",
            params={"user_id": test_user2.id},
            headers=auth_headers,
        )
        assert add_resp.status_code == 204  # No Content on success

        # User 2 should now see the room
        list_resp = await async_client.get("/api/v1/rooms", headers=auth_headers2)
        room_ids = [r["id"] for r in list_resp.json()]
        assert room_id in room_ids

    @pytest.mark.asyncio
    async def test_non_member_cannot_add_to_room(
        self, async_client, auth_headers, auth_headers2, test_user2
    ):
        """
        A user who is NOT in the room cannot add others.
        This is authorization, not authentication — the user has a valid JWT,
        but lacks the PERMISSION to perform this specific action.
        """
        # User 1 creates room — user 2 is NOT a member
        create_resp = await async_client.post(
            "/api/v1/rooms",
            json={"name": "Private"},
            headers=auth_headers,
        )
        room_id = create_resp.json()["id"]

        # User 2 tries to add someone to user 1's room
        add_resp = await async_client.post(
            f"/api/v1/rooms/{room_id}/members",
            params={"user_id": test_user2.id},
            headers=auth_headers2,  # user 2's token
        )
        assert add_resp.status_code == 403  # Forbidden
