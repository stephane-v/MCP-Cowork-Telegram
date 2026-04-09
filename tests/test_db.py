"""Tests for the SQLite database layer."""

import os
import tempfile
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio

from src.db import (
    cleanup_old_messages,
    get_conversation_threads,
    get_group_summary,
    get_messages_since,
    get_recent_messages,
    get_user_activity,
    init_db,
    insert_message,
    search_messages,
)
from src.models import TelegramMessage


@pytest_asyncio.fixture
async def db_path():
    """Create a temporary database for each test."""
    with tempfile.TemporaryDirectory() as tmpdir:
        path = os.path.join(tmpdir, "test.db")
        await init_db(path)
        yield path


def _make_msg(
    message_id: int,
    text: str = "hello",
    username: str = "alice",
    date: datetime | None = None,
    reply_to: int | None = None,
) -> TelegramMessage:
    return TelegramMessage(
        message_id=message_id,
        chat_id=-1001234567890,
        user_id=100 + message_id,
        username=username,
        first_name=username.capitalize(),
        text=text,
        date=date or datetime.now(timezone.utc),
        reply_to_message_id=reply_to,
        message_type="text",
    )


class TestInitDb:
    async def test_creates_tables(self, db_path):
        import aiosqlite

        async with aiosqlite.connect(db_path) as db:
            cursor = await db.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
            tables = {row[0] for row in await cursor.fetchall()}
        assert "messages" in tables
        assert "messages_fts" in tables

    async def test_idempotent(self, db_path):
        # Running init again should not fail
        await init_db(db_path)


class TestInsertMessage:
    async def test_insert_and_retrieve(self, db_path):
        msg = _make_msg(1, text="test message")
        await insert_message(msg, db_path)

        results = await get_recent_messages(limit=10, db_path=db_path)
        assert len(results) == 1
        assert results[0].text == "test message"
        assert results[0].author == "alice"

    async def test_duplicate_ignored(self, db_path):
        msg = _make_msg(1)
        await insert_message(msg, db_path)
        await insert_message(msg, db_path)  # same message_id

        results = await get_recent_messages(limit=10, db_path=db_path)
        assert len(results) == 1

    async def test_multiple_messages(self, db_path):
        for i in range(5):
            await insert_message(
                _make_msg(i, text=f"msg {i}", date=datetime(2025, 1, 15, 10, i, tzinfo=timezone.utc)),
                db_path,
            )

        results = await get_recent_messages(limit=10, db_path=db_path)
        assert len(results) == 5
        # Should be in chronological order
        assert results[0].text == "msg 0"
        assert results[4].text == "msg 4"


class TestGetRecentMessages:
    async def test_respects_limit(self, db_path):
        for i in range(10):
            await insert_message(
                _make_msg(i, date=datetime(2025, 1, 15, 10, i, tzinfo=timezone.utc)),
                db_path,
            )

        results = await get_recent_messages(limit=3, db_path=db_path)
        assert len(results) == 3

    async def test_empty_db(self, db_path):
        results = await get_recent_messages(limit=10, db_path=db_path)
        assert results == []


class TestSearchMessages:
    async def test_fts_search(self, db_path):
        await insert_message(_make_msg(1, text="Python is great"), db_path)
        await insert_message(_make_msg(2, text="I love JavaScript"), db_path)
        await insert_message(_make_msg(3, text="Python and Telegram"), db_path)

        results = await search_messages("Python", db_path=db_path)
        assert len(results) == 2
        texts = {r.text for r in results}
        assert "Python is great" in texts
        assert "Python and Telegram" in texts

    async def test_search_with_user_filter(self, db_path):
        await insert_message(_make_msg(1, text="Python rocks", username="alice"), db_path)
        await insert_message(_make_msg(2, text="Python rules", username="bob"), db_path)

        results = await search_messages("Python", from_user="alice", db_path=db_path)
        assert len(results) == 1
        assert results[0].author == "alice"

    async def test_search_no_results(self, db_path):
        await insert_message(_make_msg(1, text="hello world"), db_path)
        results = await search_messages("nonexistent", db_path=db_path)
        assert results == []


class TestGetMessagesSince:
    async def test_filters_by_date(self, db_path):
        base = datetime(2025, 1, 15, tzinfo=timezone.utc)
        await insert_message(_make_msg(1, text="old", date=base), db_path)
        await insert_message(
            _make_msg(2, text="new", date=base + timedelta(hours=2)), db_path
        )

        results = await get_messages_since(
            base + timedelta(hours=1), db_path=db_path
        )
        assert len(results) == 1
        assert results[0].text == "new"


class TestGetUserActivity:
    async def test_activity_summary(self, db_path):
        now = datetime.now(timezone.utc)
        for i in range(5):
            await insert_message(
                _make_msg(i, text=f"message about python topic {i}", username="alice", date=now),
                db_path,
            )

        activity = await get_user_activity("alice", days=7, db_path=db_path)
        assert activity.username == "alice"
        assert activity.message_count == 5
        assert activity.last_active is not None

    async def test_unknown_user(self, db_path):
        activity = await get_user_activity("nobody", db_path=db_path)
        assert activity.message_count == 0


class TestConversationThreads:
    async def test_threads(self, db_path):
        base = datetime(2025, 1, 15, 10, 0, tzinfo=timezone.utc)
        await insert_message(
            _make_msg(1, text="root message", date=base), db_path
        )
        await insert_message(
            _make_msg(2, text="reply 1", date=base + timedelta(minutes=1), reply_to=1),
            db_path,
        )
        await insert_message(
            _make_msg(3, text="reply 2", date=base + timedelta(minutes=2), reply_to=1),
            db_path,
        )

        threads = await get_conversation_threads(limit=10, db_path=db_path)
        assert len(threads) == 1
        assert threads[0].root_message.text == "root message"
        assert len(threads[0].replies) == 2

    async def test_no_threads(self, db_path):
        await insert_message(_make_msg(1, text="standalone"), db_path)
        threads = await get_conversation_threads(db_path=db_path)
        assert threads == []


class TestGroupSummary:
    async def test_summary(self, db_path):
        now = datetime.now(timezone.utc)
        await insert_message(_make_msg(1, text="hello", date=now), db_path)

        summary = await get_group_summary(db_path=db_path)
        assert summary["last_message"] is not None
        assert summary["messages_today"] >= 1
        assert "alice" in summary["active_users_today"]

    async def test_empty_summary(self, db_path):
        summary = await get_group_summary(db_path=db_path)
        assert summary["last_message"] is None
        assert summary["messages_today"] == 0


class TestCleanup:
    async def test_deletes_old_messages(self, db_path):
        old_date = datetime.now(timezone.utc) - timedelta(days=60)
        recent_date = datetime.now(timezone.utc)

        await insert_message(_make_msg(1, text="old", date=old_date), db_path)
        await insert_message(_make_msg(2, text="recent", date=recent_date), db_path)

        # Patch RETENTION_DAYS via module
        import src.db as db_module
        original = db_module.RETENTION_DAYS
        db_module.RETENTION_DAYS = 30

        deleted = await cleanup_old_messages(db_path=db_path)
        db_module.RETENTION_DAYS = original

        assert deleted == 1
        remaining = await get_recent_messages(limit=10, db_path=db_path)
        assert len(remaining) == 1
        assert remaining[0].text == "recent"
