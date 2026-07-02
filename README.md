# GridChat

GridChat is a real-time group chat backend. You open a WebSocket connection, send a message, and everyone else in the room receives it in milliseconds — no polling, no refresh, no delay. Under the hood it is a FastAPI server talking to PostgreSQL, with JWT authentication and an in-memory connection manager that routes messages to the right people.

This document explains how the pieces fit together from the framework level down to individual request flows.

---

## What We Built and Why

The core problem with building a chat app over plain HTTP is that HTTP is request-response only — the client has to ask the server "any new messages?" every few seconds. That works until you have 100 users, at which point you have 100 requests per second of wasted traffic returning "nothing new".

WebSockets solve this by upgrading the HTTP connection to a persistent bidirectional channel. After the handshake, the server can push messages to the client any time, with no polling required.

But WebSockets alone are not enough. You also need:
- A way to know WHO is connected (JWT auth)
- A place to store messages so latecomers can catch up (PostgreSQL)
- A data model for rooms and membership
- A clean way to handle concurrent connections without blocking (async Python)

GridChat puts all of these together.

---

## Tech Stack

| Layer | Choice | Why This One |
|---|---|---|
| Web Framework | FastAPI | Native async support, automatic OpenAPI docs, built-in WebSocket handling, Pydantic integration |
| ASGI Server | Uvicorn | Production-grade async server, works with asyncpg and WebSockets |
| Database | PostgreSQL 15 | Reliable, handles concurrent writes well, supports the connection pool sizes we need |
| ORM | SQLAlchemy 2.0 (async) | Type-safe queries, async session, relationship loading controls |
| Migrations | Alembic | Version-controlled schema changes, auto-generates diffs |
| Auth | JWT + bcrypt | Stateless — no session table needed, any server can verify any token |
| Validation | Pydantic v2 | Request bodies validated before the route runs, 422 returned automatically on bad input |
| Frontend | React + Vite (TypeScript) | Handles WebSocket lifecycle and token storage on the client side |

---

## Project Layout

```
gridchat/
├── app/
│   ├── main.py                  # App factory — wires everything together
│   ├── core/
│   │   ├── config.py            # All settings read from environment variables
│   │   ├── security.py          # JWT creation/verification, bcrypt hashing
│   │   ├── dependencies.py      # Reusable FastAPI Depends(): get_db, get_current_user
│   │   └── exceptions.py        # Custom exception classes + global error handlers
│   ├── db/
│   │   ├── base.py              # SQLAlchemy DeclarativeBase (parent of all models)
│   │   ├── session.py           # Async engine + session factory + connection pool
│   │   └── migrations/          # Alembic-generated migration scripts
│   ├── models/
│   │   ├── user.py              # User table
│   │   ├── room.py              # Room + RoomMember tables
│   │   └── message.py           # Message + UserMessageDelete tables
│   ├── schemas/
│   │   ├── user.py              # What clients send/receive about users
│   │   ├── auth.py              # Token response shape
│   │   ├── room.py              # Room create/read shapes
│   │   └── message.py           # Message shapes + WebSocket event shapes
│   ├── services/
│   │   ├── auth_service.py      # Register, login — the actual business logic
│   │   ├── room_service.py      # Create room, add member, list rooms
│   │   └── message_service.py   # Get history, delete, search, pagination
│   ├── api/v1/
│   │   ├── router.py            # Combines all sub-routers under /api/v1
│   │   └── routes/
│   │       ├── auth.py          # /register, /login, /me
│   │       ├── rooms.py         # Room CRUD + membership
│   │       ├── messages.py      # Message history + delete
│   │       └── users.py         # User search + profile update
│   ├── websocket/
│   │   ├── manager.py           # In-memory registry: rooms → [WebSocket, ...]
│   │   └── handlers.py          # Routes WebSocket events to the right handler
│   └── utils/
│       ├── decorators.py        # @log_execution, @retry with backoff, @require_room_member
│       ├── generators.py        # Lazy message chunking, streaming, pipeline pattern
│       ├── async_helpers.py     # gather_with_errors, run_with_timeout, AsyncQueue
│       └── context_managers.py  # timer, DatabaseTransaction, managed_websocket_broadcast
├── tests/
│   ├── conftest.py              # Shared fixtures (test DB, HTTP client, auth headers)
│   ├── unit/                    # Fast tests with no I/O
│   ├── integration/             # Real HTTP requests against SQLite in-memory
│   └── functional/              # Full user-journey tests
├── frontend/                    # React + Vite (TypeScript)
├── Dockerfile                   # Multi-stage backend image
├── docker-compose.yml           # Full dev stack (API + Postgres + Frontend)
├── docker-compose.prod.yml      # Production stack
└── requirements.txt
```

---

## How FastAPI Handles a Request

When a request arrives, it travels through several layers before reaching your business logic. Here is what that looks like for `GET /api/v1/auth/me`:

```
Browser sends:
  GET /api/v1/auth/me
  Authorization: Bearer eyJhbGciOiJIUzI1NiJ9...

  ↓  Uvicorn receives the TCP bytes and parses HTTP

  ↓  CORS Middleware
     Checks the Origin header against ALLOWED_ORIGINS.
     Adds Access-Control headers to the response.
     If it's a preflight (OPTIONS), returns 200 immediately.

  ↓  FastAPI Router
     Matches /api/v1/auth/me to the get_me() function in routes/auth.py.

  ↓  Dependency Injection (before the route function runs)
     FastAPI sees Depends(get_current_user) in the signature.
     get_current_user itself depends on oauth2_scheme and get_db,
     so FastAPI resolves the chain:

       1. oauth2_scheme reads the Authorization header → extracts the raw token string
       2. get_db() opens an AsyncSession from the connection pool
       3. get_current_user() decodes the JWT (CPU only, no DB)
                            queries DB once for the User row
                            raises 401 if anything is wrong

     The User object is now ready.

  ↓  Route Handler: get_me(current_user)
     One line: return UserRead.model_validate(current_user)
     Pydantic serializes the ORM object to JSON, excluding hashed_password.

  ↓  Response sent back to browser
     200 OK
     {"id": 1, "email": "alice@example.com", "username": "alice", ...}
```

The **Application Factory Pattern** in `main.py` matters for testing. Instead of `app = FastAPI()` at module level (which would be a shared global), we have `create_app()`. Each test suite calls `create_app()` and gets a fresh isolated instance.

---

## Authentication in Depth

After login, the server never needs to look up a session again. The token contains everything needed:

```
POST /api/v1/auth/login
  Body: username=alice@example.com&password=hunter2
  (form data — OAuth2 spec uses "username" field for the email)

  Service does:
    1. SELECT * FROM users WHERE email = 'alice@example.com'
    2. bcrypt.checkpw(password, user.hashed_password)  ← constant-time comparison
    3. If OK: jwt.encode({"sub": "42", "exp": now+30min}, SECRET_KEY, "HS256")
    4. Return token

  Client stores token and sends it on every future request:
    Authorization: Bearer eyJhbGc...

  Server on every protected request:
    jwt.decode(token, SECRET_KEY)
    → verifies HMAC-SHA256 signature (if someone changed "sub", signature breaks)
    → checks "exp" claim (if past, raises JWTError → 401)
    → reads "sub" → one DB query to load User
    Total: 1 CPU operation + 1 DB query. No session table needed.
```

The password is never stored. What goes into the database is a bcrypt hash like `$2b$12$EixZaYVK1fsbw1ZfbX3OXePa...`. The `$12$` is the "work factor" — it makes each hash take ~100ms intentionally, so an attacker with stolen hashes would need years to crack them rather than hours.

---

## WebSocket Flow

HTTP routes and WebSocket routes coexist in the same FastAPI app. The upgrade happens automatically when a client sends the right headers:

```
1. Client opens WebSocket:
   ws://localhost:8000/ws/5?token=eyJ...

2. Server receives the HTTP Upgrade request.
   websocket_endpoint() in main.py runs:

     await websocket.accept()             ← TCP connection upgraded
     payload = decode_access_token(token) ← validate JWT from query string
     
     # Short-lived DB check — verify user exists and is a room member
     async with AsyncSessionLocal() as db:
         user = await db.get(User, user_id)
         membership = await db.get(RoomMember, ...)
     # Session released back to pool immediately after

     await handle_websocket_connection(websocket, room_id, user)

3. handle_websocket_connection() runs for the lifetime of the connection:

     manager.connect(ws, room_id=5, user_id=42)
     # rooms[5] now contains this WebSocket

     broadcast_to_room(5, {"event": "user.joined", "sender_username": "alice"})
     # Everyone in room 5 immediately receives this

     while True:
         raw = await websocket.receive_text()  ← yields to event loop while waiting
         await _route_event(raw, room_id, user)

4. When client sends {"event": "message.send", "content": "Hey!"}:

     _route_event() parses JSON, validates with Pydantic
     → calls _handle_send_message()
       → saves Message row to DB
       → broadcast_to_room(5, {"event": "message.new", "content": "Hey!", ...})
         → iterates rooms[5] = [ws_alice, ws_bob, ws_charlie]
         → sends the JSON string to each WebSocket

5. When client disconnects (tab closed, network drop):

     WebSocketDisconnect exception breaks the while True loop
     finally block runs:
       manager.disconnect(ws, room_id=5, user_id=42)
       broadcast_to_room(5, {"event": "user.left", "sender_username": "alice"})
```

The `ConnectionManager` is a plain Python singleton with a `defaultdict(list)`:

```python
rooms = {
    5:  [ws_alice, ws_bob, ws_charlie],
    12: [ws_dave],
}
```

This works perfectly for a single Uvicorn process. If you add a second process (or second machine), each has its own dict and users on different processes cannot see each other's messages — that is when you would add Redis Pub/Sub as a message bus between processes.

---

## Database Structure

```
users
  id, email (unique), username (unique), hashed_password, is_active, bio, created_at

rooms
  id, name, is_group (true = group chat, false = DM), created_at

room_members                         ← the many-to-many join table
  id, user_id → users, room_id → rooms, role (admin/member), joined_at, last_read_at

messages
  id, content, sender_id → users, room_id → rooms, is_deleted, read_at, created_at

user_message_deletes                 ← "delete for me only"
  id, user_id → users, message_id → messages
  (unique constraint on user_id + message_id)
```

A few things worth pointing out:

**Soft delete on messages** — setting `is_deleted = True` instead of running `DELETE`. This preserves the message slot so clients can show "This message was deleted" where the message used to be, rather than a hole in the conversation.

**`last_read_at` on `room_members`** — this is how unread counts work. When you call `POST /rooms/{id}/read`, it timestamps `last_read_at = now`. The unread count query is `SELECT COUNT(*) FROM messages WHERE room_id = X AND created_at > last_read_at`.

**Cursor pagination on messages** — `GET /messages/rooms/5?before_id=123` runs `WHERE id < 123 LIMIT 50` rather than `OFFSET 450`. An offset query has to scan and discard all earlier rows every time. A cursor query hits the primary key index directly and is fast regardless of how many messages exist.

---

## Async I/O: Why It Matters

Python's GIL means only one thread runs at a time. With synchronous database calls, one slow query (50ms) blocks the entire server:

```
Request A: SELECT ... (50ms wait) ← server is stuck here, can't serve B or C
Request B: waiting...
Request C: waiting...
```

With `await`, the server yields control while waiting:

```
Request A: await db.execute(...)   ← surrenders control to event loop
  → Event loop picks up Request B: await db.execute(...)  ← also suspends
  → Event loop picks up Request C: await db.execute(...)
  → Postgres responds to A → resumes A, done in ~50ms
  → Postgres responds to B → resumes B
  → Postgres responds to C → resumes C
Total wall time: ~50ms (not 150ms)
```

This is why FastAPI + asyncpg can handle thousands of concurrent connections on a single thread. The `pool_size=15` in `session.py` means up to 15 DB queries can be in-flight simultaneously.

---

## Quick Start

```bash
# Clone and enter
git clone <repo> gridchat && cd gridchat

# With Docker (easiest):
cp .env.example .env
docker compose up --build

# Without Docker:
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # edit DATABASE_URL to point at your Postgres
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

Once running:
- API docs: `http://localhost:8000/docs` (dev mode only)
- Health check: `http://localhost:8000/health`
- WebSocket: `ws://localhost:8000/ws/{room_id}?token=<jwt>`

---

## Environment Variables

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | `postgresql+asyncpg://user:pass@host:5432/db` |
| `SECRET_KEY` | JWT signing key — change this in production |
| `ALGORITHM` | `HS256` |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | How long tokens last (default: 30) |
| `DEBUG` | `true` enables Swagger UI and verbose errors |
| `ALLOWED_ORIGINS` | Comma-separated CORS origins |

Generate a secure key for production:
```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

---

## API Reference

### Auth
```
POST  /api/v1/auth/register     { email, username, password }  →  { access_token, user }
POST  /api/v1/auth/login        form: username + password       →  { access_token, user }
GET   /api/v1/auth/me                                           →  { id, email, username, ... }
```

### Rooms
```
POST  /api/v1/rooms              { name, is_group }  →  room (creator becomes admin)
GET   /api/v1/rooms                                  →  [room, ...] with unread counts
GET   /api/v1/rooms/{id}/members                     →  [{ username, role }, ...]
POST  /api/v1/rooms/{id}/members?user_id=X           →  204
POST  /api/v1/rooms/{id}/read                        →  204 (clears unread count)
DELETE /api/v1/rooms/{id}                            →  204 (admin only)
```

### Messages
```
GET    /api/v1/messages/rooms/{id}?limit=50&before_id=X  →  [message, ...] newest first
GET    /api/v1/messages/search?room_id=X&q=term          →  [message, ...]
DELETE /api/v1/messages/{id}                             →  204 (soft-delete, sender only)
DELETE /api/v1/messages/{id}/me                          →  204 (hide for current user)
```

### Users
```
GET    /api/v1/users?q=term    →  [user, ...] (excludes self, max 20)
GET    /api/v1/users/{id}      →  user
PATCH  /api/v1/users/me        { username?, bio? }  →  updated user
```

### WebSocket events

| Direction | Event | What It Does |
|---|---|---|
| Client → Server | `message.send` | Send a message to the room |
| Client → Server | `message.typing` | Broadcast typing indicator |
| Client → Server | `message.read` | Mark a message as read |
| Client → Server | `ping` | Keep-alive (server replies with `pong`) |
| Server → Client | `message.new` | New message arrived |
| Server → Client | `message.deleted` | A message was soft-deleted |
| Server → Client | `user.joined` | Someone connected to the room |
| Server → Client | `user.left` | Someone disconnected |
| Server → Client | `user.typing` | Someone is typing |
| Server → Client | `message.read` | Read receipt for a message |
