"""
test_context_managers.py — Unit tests for app/utils/context_managers.py
"""

import pytest
import time

from app.utils.context_managers import timer, DatabaseTransaction


class TestTimerContextManager:

    def test_timer_does_not_suppress_exceptions(self):
        """
        If the body raises an exception, timer's finally block still runs,
        but the exception propagates. Timer should NEVER suppress exceptions.
        """
        with pytest.raises(ValueError):
            with timer("test_operation"):
                raise ValueError("something went wrong")
        # If we reach here, the exception WAS raised (not suppressed) — correct

    def test_timer_runs_the_body(self):
        """The code inside `with timer():` actually executes."""
        executed = []
        with timer("test"):
            executed.append(True)
        assert executed == [True]

    def test_timer_allows_normal_completion(self):
        """No exception → timer exits cleanly."""
        result = None
        with timer("test"):
            result = 42
        assert result == 42


class TestDatabaseTransactionContextManager:

    @pytest.mark.asyncio
    async def test_commit_on_success(self):
        """
        When no exception is raised, the transaction should commit.
        We verify by checking that session.commit() was called.
        """
        from unittest.mock import AsyncMock, MagicMock

        mock_session = AsyncMock()
        # begin_nested() returns a context manager — mock it
        mock_nested = AsyncMock()
        mock_session.begin_nested = AsyncMock(return_value=mock_nested)

        txn = DatabaseTransaction(mock_session)
        async with txn:
            pass  # no exception

        # Verify commit was called (not rollback)
        mock_session.commit.assert_called_once()
        mock_session.rollback.assert_not_called()

    @pytest.mark.asyncio
    async def test_rollback_on_exception(self):
        """
        When an exception is raised inside the context, rollback should be called
        and the exception should propagate.
        """
        from unittest.mock import AsyncMock

        mock_session = AsyncMock()

        txn = DatabaseTransaction(mock_session)

        with pytest.raises(RuntimeError, match="test error"):
            async with txn:
                raise RuntimeError("test error")

        # Verify rollback was called
        mock_session.rollback.assert_called_once()
        mock_session.commit.assert_not_called()
