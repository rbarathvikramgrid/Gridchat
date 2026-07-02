"""
test_generators.py — Unit tests for app/utils/generators.py

These tests verify generator behavior:
  - Correct chunking
  - Lazy evaluation (generators don't run until iterated)
  - Proper exhaustion
  - Pipeline composition
"""

import pytest
from unittest.mock import MagicMock

from app.utils.generators import chunk_messages, filter_deleted, format_for_client, process_message_pipeline


class TestChunkMessages:

    def test_chunks_list_into_correct_sizes(self):
        """List of 10 items with chunk_size=3 → [3, 3, 3, 1] chunks."""
        items = list(range(10))
        chunks = list(chunk_messages(items, chunk_size=3))
        assert len(chunks) == 4  # ceil(10/3) = 4 chunks
        assert chunks[0] == [0, 1, 2]
        assert chunks[1] == [3, 4, 5]
        assert chunks[2] == [6, 7, 8]
        assert chunks[3] == [9]       # last chunk has remainder

    def test_empty_list_yields_no_chunks(self):
        """Empty input → empty generator (no iterations)."""
        chunks = list(chunk_messages([], chunk_size=10))
        assert chunks == []

    def test_chunk_size_larger_than_list(self):
        """If chunk_size > len(list), yields one chunk with all items."""
        items = [1, 2, 3]
        chunks = list(chunk_messages(items, chunk_size=100))
        assert chunks == [[1, 2, 3]]

    def test_returns_generator_not_list(self):
        """chunk_messages should return a generator, not a list (lazy evaluation)."""
        import types
        result = chunk_messages([1, 2, 3], chunk_size=2)
        # GeneratorType confirms it's a lazy generator
        assert isinstance(result, types.GeneratorType)

    def test_generator_is_lazy(self):
        """
        The generator body doesn't execute until iterated.
        Demonstrates: calling chunk_messages() is instant even for huge input.
        The work only happens when you iterate (call next()).
        """
        # This would be huge if evaluated eagerly, but generator just stores the params
        huge_range = range(10_000_000)
        gen = chunk_messages(list(huge_range), chunk_size=1000)
        # Just creating the generator is instant
        # Calling next() processes one chunk
        first_chunk = next(gen)
        assert len(first_chunk) == 1000
        assert first_chunk[0] == 0


class TestFilterDeleted:

    def _make_message(self, id: int, is_deleted: bool):
        """Helper: creates a mock message object."""
        msg = MagicMock()
        msg.id = id
        msg.is_deleted = is_deleted
        msg.content = f"Message {id}"
        return msg

    def test_filters_out_deleted_messages(self):
        """Only non-deleted messages pass through the filter."""
        messages = [
            self._make_message(1, is_deleted=False),
            self._make_message(2, is_deleted=True),   # should be filtered
            self._make_message(3, is_deleted=False),
        ]
        result = list(filter_deleted(messages))
        assert len(result) == 2
        assert result[0].id == 1
        assert result[1].id == 3

    def test_all_deleted_returns_empty(self):
        messages = [self._make_message(i, is_deleted=True) for i in range(5)]
        result = list(filter_deleted(messages))
        assert result == []

    def test_none_deleted_returns_all(self):
        messages = [self._make_message(i, is_deleted=False) for i in range(5)]
        result = list(filter_deleted(messages))
        assert len(result) == 5


class TestProcessPipeline:

    def _make_message(self, id: int, is_deleted: bool, created_at=None):
        from datetime import datetime, timezone
        msg = MagicMock()
        msg.id = id
        msg.is_deleted = is_deleted
        msg.content = f"Content {id}"
        msg.sender_id = 1
        msg.created_at = created_at or datetime.now(timezone.utc)
        return msg

    def test_pipeline_filters_and_formats(self):
        """
        Pipeline: raw messages → filter deleted → format for JSON.
        Deleted messages should not appear in output.
        Output should be dicts (JSON-serializable).
        """
        messages = [
            self._make_message(1, is_deleted=False),
            self._make_message(2, is_deleted=True),   # filtered out
            self._make_message(3, is_deleted=False),
        ]
        result = list(process_message_pipeline(messages))
        assert len(result) == 2
        # Output should be dicts, not objects
        assert isinstance(result[0], dict)
        assert result[0]["id"] == 1
        assert result[1]["id"] == 3

    def test_pipeline_is_a_generator(self):
        """The pipeline is lazy — returns a generator, not a list."""
        import types
        messages = [self._make_message(1, is_deleted=False)]
        result = process_message_pipeline(messages)
        assert isinstance(result, types.GeneratorType)
