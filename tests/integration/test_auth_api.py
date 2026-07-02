"""
test_auth_api.py — Integration tests for POST /api/v1/auth/*

INTEGRATION TESTS:
  Unlike unit tests (pure logic, mocked dependencies), integration tests:
  - Use a REAL database (SQLite in-memory via conftest.py fixtures)
  - Make REAL HTTP requests through the full FastAPI request pipeline
  - Test middleware, route handlers, services, and DB all together
  - Verify that all the layers WORK TOGETHER correctly

WHY INTEGRATION TESTS CATCH DIFFERENT BUGS THAN UNIT TESTS:
  Unit test: "hash_password() returns a bcrypt string" ✓
  Integration test: "POST /register stores a hashed password and returns a JWT" ✓
  Only the integration test catches: "I forgot to call hash_password() in the service",
  or "the DB constraint on email uniqueness is not wired up correctly",
  or "the JSON response schema doesn't match what the client expects".

WHAT httpx.AsyncClient DOES:
  Makes real HTTP requests to the FastAPI ASGI app in-process (no network).
  Goes through: middleware → route handler → service → DB → response serialization.
  The full stack, without starting a server.
"""

import pytest


@pytest.mark.integration
class TestRegister:

    @pytest.mark.asyncio
    async def test_register_new_user_returns_201(self, async_client):
        """
        Happy path: registering a new user returns 201 Created with a JWT token.
        This tests the full flow: HTTP → route → service → DB INSERT → JWT creation.
        """
        response = await async_client.post(
            "/api/v1/auth/register",
            json={
                "email": "newuser@gridchat.com",
                "username": "newuser",
                "password": "password123",
            },
        )
        assert response.status_code == 201
        data = response.json()
        # Response must have an access_token (JWT)
        assert "access_token" in data
        assert data["token_type"] == "bearer"
        # Response must include user info (so client doesn't need another request)
        assert "user" in data
        assert data["user"]["email"] == "newuser@gridchat.com"
        # CRITICAL: password must NOT be in the response
        assert "password" not in data["user"]
        assert "hashed_password" not in data["user"]

    @pytest.mark.asyncio
    async def test_register_duplicate_email_returns_409(self, async_client, test_user):
        """
        Registering with an already-taken email returns 409 Conflict.
        test_user fixture already inserted a user with test@gridchat.com.
        """
        response = await async_client.post(
            "/api/v1/auth/register",
            json={
                "email": "test@gridchat.com",   # same as test_user
                "username": "differentusername",
                "password": "password123",
            },
        )
        assert response.status_code == 409

    @pytest.mark.asyncio
    async def test_register_invalid_email_returns_422(self, async_client):
        """
        Invalid email format → Pydantic validation fails → 422 Unprocessable Entity.
        This is caught BEFORE the route handler runs — pure validation layer.
        """
        response = await async_client.post(
            "/api/v1/auth/register",
            json={
                "email": "not-an-email",
                "username": "someuser",
                "password": "password123",
            },
        )
        assert response.status_code == 422

    @pytest.mark.asyncio
    async def test_register_short_password_returns_422(self, async_client):
        """Password shorter than 8 chars → 422."""
        response = await async_client.post(
            "/api/v1/auth/register",
            json={
                "email": "valid@email.com",
                "username": "someuser",
                "password": "short",
            },
        )
        assert response.status_code == 422

    @pytest.mark.asyncio
    async def test_register_token_is_usable(self, async_client):
        """
        The token returned by register should work immediately for authenticated endpoints.
        This tests the FULL cycle: register → use token → get profile.
        """
        # Register
        reg_response = await async_client.post(
            "/api/v1/auth/register",
            json={
                "email": "tokentest@gridchat.com",
                "username": "tokentest",
                "password": "password123",
            },
        )
        assert reg_response.status_code == 201
        token = reg_response.json()["access_token"]

        # Use the token immediately
        me_response = await async_client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert me_response.status_code == 200
        assert me_response.json()["email"] == "tokentest@gridchat.com"


@pytest.mark.integration
class TestLogin:

    @pytest.mark.asyncio
    async def test_login_valid_credentials_returns_200(self, async_client, test_user):
        """
        Valid email + password → 200 OK with JWT.
        Note: FastAPI's OAuth2PasswordRequestForm requires form data, not JSON.
        """
        response = await async_client.post(
            "/api/v1/auth/login",
            data={                             # form data, NOT json
                "username": "test@gridchat.com",   # OAuth2 form field is "username"
                "password": "testpassword123",
            },
        )
        assert response.status_code == 200
        data = response.json()
        assert "access_token" in data
        assert data["user"]["email"] == "test@gridchat.com"

    @pytest.mark.asyncio
    async def test_login_wrong_password_returns_401(self, async_client, test_user):
        """Wrong password → 401 Unauthorized."""
        response = await async_client.post(
            "/api/v1/auth/login",
            data={"username": "test@gridchat.com", "password": "wrongpassword"},
        )
        assert response.status_code == 401

    @pytest.mark.asyncio
    async def test_login_nonexistent_user_returns_401(self, async_client):
        """
        Login with unknown email → 401.
        IMPORTANT: Same response as wrong password. We never distinguish
        "email not found" from "wrong password" — prevents email enumeration attacks.
        """
        response = await async_client.post(
            "/api/v1/auth/login",
            data={"username": "ghost@nowhere.com", "password": "anypassword123"},
        )
        assert response.status_code == 401

    @pytest.mark.asyncio
    async def test_login_case_insensitive_email(self, async_client, test_user):
        """
        Email lookup should be case-insensitive.
        "Test@GridChat.com" == "test@gridchat.com" for authentication purposes.
        We normalize to lowercase on registration, so mixed-case lookups must also normalize.
        """
        response = await async_client.post(
            "/api/v1/auth/login",
            data={"username": "TEST@GRIDCHAT.COM", "password": "testpassword123"},
        )
        assert response.status_code == 200


@pytest.mark.integration
class TestGetMe:

    @pytest.mark.asyncio
    async def test_get_me_with_valid_token_returns_200(self, async_client, auth_headers):
        """GET /auth/me with valid JWT → returns current user profile."""
        response = await async_client.get("/api/v1/auth/me", headers=auth_headers)
        assert response.status_code == 200
        data = response.json()
        assert data["email"] == "test@gridchat.com"
        assert "hashed_password" not in data  # never expose

    @pytest.mark.asyncio
    async def test_get_me_without_token_returns_401(self, async_client):
        """No Authorization header → 401 Unauthorized."""
        response = await async_client.get("/api/v1/auth/me")
        assert response.status_code == 401

    @pytest.mark.asyncio
    async def test_get_me_with_invalid_token_returns_401(self, async_client):
        """Garbage token → 401."""
        response = await async_client.get(
            "/api/v1/auth/me",
            headers={"Authorization": "Bearer this.is.garbage"},
        )
        assert response.status_code == 401
