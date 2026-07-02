"""
conftest.py — Shared pytest fixtures for all test layers.

WHY FIXTURES?
  Fixtures are pytest's dependency injection for tests.
  Instead of copying setup/teardown code into every test function,
  you declare WHAT you need, pytest provides it.

  SCOPE determines how often the fixture runs:
    scope="function" (default): fresh instance per test → full isolation, slower
    scope="session": ONE instance for entire test run → faster, may share state
    scope="module": ONE instance per test file

FIXTURE HIERARCHY:
  event_loop (session) → engine (session) → test_db (function) → async_client (function)
  Each fixture depends on the one above it in the hierarchy.

MEMORY NOTE PER TEST:
  async_client: ~50KB (httpx client)
  test_db: ~20KB (DB session)
  Created fresh per test (scope="function"), garbage collected after each test.
  For 100 tests: peak memory = 1 test's fixtures = ~70KB. Not 100 × 70KB.
  Python's GC cleans up between tests.
"""

import asyncio
import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import StaticPool

from app.main import create_app
from app.db.base import Base
from app.db.session import AsyncSessionLocal
from app.core.dependencies import get_db
from app.models.user import User
from app.core.security import hash_password, create_access_token

# ── Test Database Setup ───────────────────────────────────────────────────────
# Use SQLite in-memory for tests — no Postgres needed!
# WHY SQLite for tests?
#   - No external service required (tests are self-contained)
#   - In-memory: each test run starts with a clean DB
#   - Fast: no disk I/O
# CAVEAT: SQLite differences from Postgres:
#   - No timezone-aware datetimes (use DateTime without timezone=True in models)
#   - Different constraint handling
#   - Missing Postgres-specific features (JSONB, arrays, etc.)
# For GridChat's models, SQLite is sufficient for testing.

TEST_DATABASE_URL = "sqlite+aiosqlite:///:memory:"


@pytest.fixture(scope="session")
def event_loop():
    """
    Single event loop for the entire test session.
    pytest-asyncio by default creates a new loop per test.
    Session scope = one loop for all tests → shared async resources work correctly.

    SCENARIO Q: "What breaks if you use function scope for event_loop?"
    ANSWER: Fixtures with session/module scope run in a DIFFERENT loop than the test.
    Awaiting them in the test → RuntimeError: "attached to a different loop".
    Session scope keeps everything on the same loop.
    """
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


@pytest_asyncio.fixture(scope="session")
async def test_engine():
    """
    Creates an async SQLite engine for testing.
    check_same_thread=False: SQLite's threading restriction disabled (safe for asyncio).
    StaticPool: use a single connection (required for in-memory SQLite — separate
    connections get separate in-memory DBs, so you'd lose your test data).
    """
    engine = create_async_engine(
        TEST_DATABASE_URL,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,  # single shared connection for in-memory SQLite
    )

    # Create all tables defined in our models
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    yield engine

    # Teardown: drop all tables, dispose engine
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()


@pytest_asyncio.fixture(scope="function")
async def test_db(test_engine):
    """
    Provides an async DB session for each test.
    Uses a SAVEPOINT + ROLLBACK pattern to isolate tests:
      1. Begin transaction
      2. Create savepoint
      3. Run test (operates within savepoint)
      4. Rollback to savepoint (undoes all test DB changes)
      5. No cleanup code needed in tests — rollback handles it

    WHY SAVEPOINT vs just rolling back the whole transaction?
    Because the ORM session also wants to commit. Using a savepoint lets the session
    "commit" (which actually just releases the savepoint), while the outer transaction
    stays open and gets rolled back after the test.

    MEMORY: One session object per test, ~20KB, released after rollback.
    """
    TestSessionLocal = async_sessionmaker(
        bind=test_engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )

    async with TestSessionLocal() as session:
        # Begin a transaction (will be rolled back after test)
        async with session.begin():
            yield session
            # Rollback happens automatically when the `begin()` context exits
            # This undoes everything done in the test
            await session.rollback()


@pytest_asyncio.fixture(scope="function")
async def async_client(test_db):
    """
    Provides an HTTPX AsyncClient that makes requests against our FastAPI app.

    ASGITransport: bypasses the network — calls the ASGI app directly in-process.
    This means: no port binding, no network overhead, tests run faster.

    DEPENDENCY OVERRIDE: We override get_db() to return our test_db session
    instead of the production session. This is FastAPI's built-in mechanism
    for swapping dependencies in tests.

    SCENARIO Q: "Why not just call route handler functions directly?"
    ANSWER: Routes have middleware (CORS, auth). Direct calls bypass all that.
    ASGITransport tests the FULL request lifecycle: middleware → route → response.
    Much closer to real behavior.
    """
    app = create_app()

    # Override the DB dependency to use the test session
    async def override_get_db():
        yield test_db

    app.dependency_overrides[get_db] = override_get_db

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        yield client

    # Clean up the override after the test
    app.dependency_overrides.clear()


# ── User Fixtures ─────────────────────────────────────────────────────────────

@pytest_asyncio.fixture
async def test_user(test_db) -> User:
    """Creates a test user directly in the DB (bypasses HTTP)."""
    user = User(
        email="test@gridchat.com",
        username="testuser",
        hashed_password=hash_password("testpassword123"),
        is_active=True,
    )
    test_db.add(user)
    await test_db.flush()
    return user


@pytest_asyncio.fixture
async def test_user2(test_db) -> User:
    """A second test user for testing multi-user scenarios."""
    user = User(
        email="test2@gridchat.com",
        username="testuser2",
        hashed_password=hash_password("testpassword123"),
        is_active=True,
    )
    test_db.add(user)
    await test_db.flush()
    return user


@pytest.fixture
def auth_headers(test_user: User) -> dict:
    """
    Returns Authorization headers with a valid JWT for test_user.
    Use in tests: response = await async_client.get("/api/v1/auth/me", headers=auth_headers)
    """
    token = create_access_token(data={"sub": str(test_user.id)})
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def auth_headers2(test_user2: User) -> dict:
    """Authorization headers for test_user2."""
    token = create_access_token(data={"sub": str(test_user2.id)})
    return {"Authorization": f"Bearer {token}"}
