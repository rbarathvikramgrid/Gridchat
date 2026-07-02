# Testing in GridChat

Testing a chat app has some genuinely tricky parts — async code, WebSocket connections, JWT tokens, database state that needs to be clean for every test. This document explains the approach we took, why it works, and how to run everything.

---

## The Testing Pyramid

We have three levels of tests, and they serve different purposes:

```
                     ┌──────────────────┐
                     │   Functional     │  Full user journeys (slow, few)
                     ├──────────────────┤
                   ┌─┤   Integration    │  Real HTTP + real DB (medium speed)
                 ┌─┤ ├──────────────────┤
               ┌─┤ │ │      Unit        │  Pure logic, no I/O (fast, many)
               └─┴─┴─┴──────────────────┘
```

**Unit tests** (`tests/unit/`) — these test a single function in isolation with no external dependencies. No database, no network, no file system. They run in milliseconds. If a unit test fails, the bug is exactly in the function under test.

**Integration tests** (`tests/integration/`) — these make real HTTP requests against a real database (SQLite in-memory). They test that the layers work together: a route handler correctly calls a service, the service correctly writes to the DB, the response is correctly serialized. When you break a unit test you know the logic is wrong. When you break an integration test you know the wiring is wrong.

**Functional tests** (`tests/functional/`) — these test complete user stories from end to end. Register → login → create room → send message → verify history. They are intentionally slow and there are fewer of them. A failing functional test tells you a user workflow is broken, even if all unit and integration tests pass.

---

## How We Set Up the Test Database

This is the part that trips most people up. Here is the key decision: **we use SQLite in-memory instead of spinning up a real PostgreSQL server for tests**.

Why? PostgreSQL requires a running server, user setup, and a DB — too much ceremony for fast tests. SQLite runs entirely in process memory, no server needed. Our ORM models work on both because SQLAlchemy abstracts the driver.

The one important caveat: SQLite lacks some PostgreSQL features (arrays, JSONB, timezone-aware timestamps behave differently). For GridChat's data model, SQLite is sufficient.

Here is the full fixture chain defined in `conftest.py`:

```
event_loop (session scope)
  └── test_engine (session scope)
        └── test_db (function scope)
              └── async_client (function scope)
                    └── test_user / test_user2 / auth_headers
```

**`event_loop`** (session scope) — One asyncio event loop for the entire test run. This is required because SQLAlchemy's async engine needs to live on the same loop as the tests. A new loop per test would cause "attached to a different loop" errors when fixtures try to share state.

**`test_engine`** (session scope) — Creates the SQLite engine once and runs `Base.metadata.create_all` to create all tables. Runs `drop_all` after the entire test session is done. Creating tables is slow relative to individual tests, so session scope means we pay that cost once.

**`test_db`** (function scope) — This is where isolation happens. For each test:

```python
async with session.begin():    # start a transaction
    yield session              # test runs inside this transaction
    await session.rollback()   # undo EVERYTHING the test did
```

Every test gets a clean slate without actually truncating or recreating tables. The rollback is instant. This is the savepoint pattern — the test can `flush()` to get generated IDs, the ORM can read its own writes, but at the end nothing is committed to the underlying SQLite file (which is in memory anyway).

**`async_client`** — An HTTPX `AsyncClient` configured with `ASGITransport`. This calls the FastAPI ASGI app directly in process, bypassing the network entirely. Tests run at in-process speed while still exercising the full HTTP pipeline: CORS middleware, routing, authentication, response serialization.

The client also overrides FastAPI's `get_db` dependency to inject the test session:

```python
async def override_get_db():
    yield test_db               # same session the test is using

app.dependency_overrides[get_db] = override_get_db
```

This is why writes the route handler makes are visible to the test and get rolled back with everything else.

---

## Running Tests

```bash
# Install extra test dependency (SQLite async driver)
pip install aiosqlite

# Run everything
pytest

# Run by type
pytest -m unit          # fast, no DB — great for quick feedback while coding
pytest -m integration   # HTTP + DB
pytest -m functional    # full flows

# A specific file
pytest tests/unit/test_security.py -v

# Stop at the first failure
pytest -x

# Coverage report in the terminal
pytest --cov=app --cov-report=term-missing

# Coverage as an HTML report you can browse
pytest --cov=app --cov-report=html
open htmlcov/index.html
```

The `pytest.ini` sets `asyncio_mode = auto`, which means you do not need `@pytest.mark.asyncio` on every async test — pytest handles it automatically.

---

## Unit Tests

Location: `tests/unit/`

These are the simplest and fastest tests. They import a function, call it with inputs, and assert on the output. No fixtures needed beyond the basics.

### `test_security.py` — Password hashing and JWT

```python
class TestPasswordHashing:
    def test_hash_same_input_different_output(self):
        # Two hashes of the same password must differ (random salt)
        assert hash_password("abc") != hash_password("abc")

    def test_verify_correct_password(self):
        hashed = hash_password("correct")
        assert verify_password("correct", hashed) is True

    def test_verify_wrong_password(self):
        hashed = hash_password("correct")
        assert verify_password("wrong", hashed) is False

class TestJWTTokens:
    def test_decode_valid_token(self):
        token = create_access_token({"sub": "42"})
        payload = decode_access_token(token)
        assert payload["sub"] == "42"

    def test_decode_expired_token_returns_none(self):
        # Negative expiry = already expired
        token = create_access_token({"sub": "1"}, timedelta(minutes=-1))
        assert decode_access_token(token) is None

    def test_decode_tampered_token_returns_none(self):
        token = create_access_token({"sub": "42"})
        tampered = token[:-1] + ("0" if token[-1] != "0" else "1")
        assert decode_access_token(tampered) is None
```

Notice the test naming convention: `test_<what>_<condition>_<expected>`. When a test fails, the name tells you exactly what broke without reading the body.

### `test_generators.py` — Generator and pipeline logic

These test that `chunk_messages()` correctly splits lists into batches, that `filter_deleted()` skips deleted messages, and that `process_message_pipeline()` combines the two correctly — all with simple mock objects, no DB needed.

### `test_ws_manager.py` — WebSocket connection manager

```python
async def test_connect_registers_websocket():
    manager = ConnectionManager()
    ws = AsyncMock()
    await manager.connect(ws, room_id=1, user_id=42)
    assert ws in manager.rooms[1]
    assert manager.user_connections[42] == ws

async def test_disconnect_cleans_up_empty_room():
    manager = ConnectionManager()
    ws = AsyncMock()
    await manager.connect(ws, room_id=1, user_id=42)
    manager.disconnect(ws, room_id=1, user_id=42)
    assert 1 not in manager.rooms   # empty room is deleted, not left as []
```

We use `unittest.mock.AsyncMock` to simulate WebSocket objects without actually opening a network connection.

---

## Integration Tests

Location: `tests/integration/`

These use `async_client` to make real HTTP requests through the full FastAPI stack, hitting the test SQLite database.

### `test_auth_api.py`

The auth tests cover the full register → login → use token cycle:

```python
async def test_register_new_user_returns_201(self, async_client):
    response = await async_client.post("/api/v1/auth/register", json={
        "email": "alice@example.com",
        "username": "alice",
        "password": "password123",
    })
    assert response.status_code == 201
    assert "access_token" in response.json()
    assert "hashed_password" not in response.json()["user"]  # never leak this

async def test_register_duplicate_email_returns_409(self, async_client, test_user):
    # test_user already has test@gridchat.com registered
    response = await async_client.post("/api/v1/auth/register", json={
        "email": "test@gridchat.com",
        "username": "someone_else",
        "password": "password123",
    })
    assert response.status_code == 409

async def test_login_wrong_password_returns_401(self, async_client, test_user):
    response = await async_client.post("/api/v1/auth/login",
        data={"username": "test@gridchat.com", "password": "wrongpassword"},
    )
    assert response.status_code == 401

async def test_login_case_insensitive_email(self, async_client, test_user):
    # "TEST@GRIDCHAT.COM" should find the same user as "test@gridchat.com"
    response = await async_client.post("/api/v1/auth/login",
        data={"username": "TEST@GRIDCHAT.COM", "password": "testpassword123"},
    )
    assert response.status_code == 200
```

Notice that the `/login` endpoint uses `data=` (form data), not `json=`. This is because FastAPI's `OAuth2PasswordRequestForm` expects `Content-Type: application/x-www-form-urlencoded`, matching the OAuth2 spec.

### `test_rooms_api.py`

Room tests check that membership gating works — a user cannot read messages from a room they are not in, and only admins can delete rooms.

### `test_messages_api.py`

Message tests verify cursor pagination: first fetch returns the latest 50, second fetch with `before_id` returns the next 50 without duplicates or gaps.

---

## Functional Tests

Location: `tests/functional/`

These test complete workflows — the kind of scenario a QA engineer would describe in plain English.

### Registration → Token → Profile

```python
async def test_full_registration_and_login_cycle(self, async_client):
    # Register
    resp = await async_client.post("/api/v1/auth/register", json={...})
    token = resp.json()["access_token"]

    # Use the token immediately (should work without a separate login step)
    me = await async_client.get("/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"}
    )
    assert me.json()["email"] == "flow_test@gridchat.com"
```

### Room Creation → Member Add → Message History

```python
async def test_create_room_and_retrieve_messages(self, ...):
    # User 1 creates a room
    room = await async_client.post("/api/v1/rooms", json={"name": "GridTeam"}, headers=auth1)
    room_id = room.json()["id"]

    # User 1 adds User 2
    await async_client.post(f"/api/v1/rooms/{room_id}/members?user_id={user2.id}", headers=auth1)

    # Insert 3 messages directly into DB (simulates what the WS handler does)
    for i in range(3):
        test_db.add(Message(content=f"msg {i}", sender_id=user1.id, room_id=room_id))
    await test_db.flush()

    # Both users should see all 3 messages
    hist1 = await async_client.get(f"/api/v1/messages/rooms/{room_id}", headers=auth1)
    hist2 = await async_client.get(f"/api/v1/messages/rooms/{room_id}", headers=auth2)
    assert len(hist1.json()) == 3
    assert len(hist2.json()) == 3
```

### WebSocket Manager: Broadcast Behavior

For WebSocket tests, we test the `ConnectionManager` directly with mock WebSocket objects rather than opening real network connections:

```python
async def test_two_users_both_receive_broadcast(self):
    manager = ConnectionManager()
    ws1, ws2 = AsyncMock(), AsyncMock()

    await manager.connect(ws1, room_id=1, user_id=100)
    await manager.connect(ws2, room_id=1, user_id=200)

    await manager.broadcast_to_room(1, {"event": "message.new", "content": "Hello"})

    ws1.send_text.assert_called_once()
    ws2.send_text.assert_called_once()

async def test_disconnect_stops_receiving(self):
    # After user 1 disconnects, only user 2 gets the next message
    manager.disconnect(ws1, room_id=1, user_id=100)
    await manager.broadcast_to_room(1, {"event": "message.new", "content": "still here"})
    ws1.send_text.assert_not_called()
    ws2.send_text.assert_called_once()
```

### Delete Flow End-to-End

```python
async def test_delete_message_end_to_end(self, ...):
    # 1. Insert a message
    msg = Message(content="I will be deleted", sender_id=user.id, room_id=room.id)
    test_db.add(msg)
    await test_db.flush()

    # 2. Confirm it appears in history
    before = await async_client.get(f"/api/v1/messages/rooms/{room.id}", headers=auth)
    assert msg.id in [m["id"] for m in before.json()]

    # 3. Delete it
    await async_client.delete(f"/api/v1/messages/{msg.id}", headers=auth)

    # 4. Confirm it no longer appears (soft-deleted messages are filtered out)
    after = await async_client.get(f"/api/v1/messages/rooms/{room.id}", headers=auth)
    assert msg.id not in [m["id"] for m in after.json()]
```

---

## CI Pipeline

The GitHub Actions workflow (`.github/workflows/ci.yml`) runs on every push to `main` or `develop`:

```
1. Set up Python 3.11
2. Cache pip (keyed on requirements.txt hash — skips install if unchanged)
3. pip install -r requirements.txt aiosqlite
4. pytest tests/unit/ -m unit --no-cov
5. pytest tests/integration/ -m integration --no-cov
6. pytest tests/functional/ -m functional --no-cov
7. pytest --cov=app --cov-report=xml --cov-fail-under=70
   (fails if coverage drops below 70%)
8. Upload coverage.xml as an artifact
9. [If tests pass] Build Docker image and verify it starts
```

The coverage gate at step 7 ensures new code gets tested. The Docker build gate at step 9 catches issues like missing environment variables or broken imports that only surface when the image is built clean.

---

## Common Issues

**`aiosqlite` not installed**

```
ModuleNotFoundError: No module named 'aiosqlite'
```

The SQLite async driver is not in `requirements.txt` (it is only needed for tests). Install it separately:
```bash
pip install aiosqlite
```

**`RuntimeError: Event loop is closed`**

This usually means a fixture with `scope="session"` is being awaited after the event loop teardown. Check that `event_loop` fixture has `scope="session"` in `conftest.py`.

**Test isolation — one test affects another**

Each test should roll back cleanly. If you see data leaking between tests, check that you are using the `test_db` fixture (which rolls back) and not `AsyncSessionLocal()` directly (which would not roll back).

**`409 Conflict` on register in a test that should succeed**

Another test probably ran and left a user with the same email in the database. This means the rollback is not working — confirm `test_db` is in the test's fixture arguments.
