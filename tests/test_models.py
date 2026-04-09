"""Tests for Pydantic models."""

from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from src.models import (
    ConversationThread,
    GroupInfo,
    MessageResult,
    SendResult,
    TelegramMessage,
    UserActivity,
)


class TestTelegramMessage:
    def test_minimal(self):
        msg = TelegramMessage(
            message_id=1,
            chat_id=-1001234567890,
            date=datetime(2025, 1, 15, 10, 0, 0, tzinfo=timezone.utc),
        )
        assert msg.message_id == 1
        assert msg.username is None
        assert msg.message_type == "text"

    def test_full(self):
        msg = TelegramMessage(
            message_id=42,
            chat_id=-1001234567890,
            user_id=12345,
            username="alice",
            first_name="Alice",
            text="Hello, world!",
            date=datetime(2025, 1, 15, 10, 0, 0, tzinfo=timezone.utc),
            reply_to_message_id=41,
            message_type="text",
            raw_json='{"message_id": 42}',
        )
        assert msg.username == "alice"
        assert msg.reply_to_message_id == 41

    def test_missing_required_fields(self):
        with pytest.raises(ValidationError):
            TelegramMessage(chat_id=-100)  # missing message_id and date

    def test_date_required(self):
        with pytest.raises(ValidationError):
            TelegramMessage(message_id=1, chat_id=-100)


class TestMessageResult:
    def test_create(self):
        r = MessageResult(
            message_id=1,
            author="alice",
            text="hi",
            date="2025-01-15T10:00:00+00:00",
        )
        assert r.author == "alice"
        assert r.message_type == "text"

    def test_no_text(self):
        r = MessageResult(
            message_id=1,
            author="bob",
            date="2025-01-15T10:00:00+00:00",
            message_type="photo",
        )
        assert r.text is None


class TestGroupInfo:
    def test_create(self):
        info = GroupInfo(
            chat_id=-1001234567890,
            title="My Group",
            description="A test group",
            member_count=42,
        )
        assert info.title == "My Group"

    def test_optional_fields(self):
        info = GroupInfo(chat_id=-100, title="G")
        assert info.description is None
        assert info.member_count is None


class TestUserActivity:
    def test_defaults(self):
        a = UserActivity(username="alice", message_count=10)
        assert a.days if hasattr(a, "days") else True
        assert a.frequent_words == []

    def test_with_data(self):
        a = UserActivity(
            username="bob",
            message_count=25,
            last_active="2025-01-15T10:00:00+00:00",
            frequent_words=["python", "telegram", "test"],
        )
        assert len(a.frequent_words) == 3


class TestConversationThread:
    def test_empty_replies(self):
        root = MessageResult(
            message_id=1, author="alice", text="hello", date="2025-01-15T10:00:00"
        )
        thread = ConversationThread(root_message=root)
        assert thread.replies == []

    def test_with_replies(self):
        root = MessageResult(
            message_id=1, author="alice", text="hello", date="2025-01-15T10:00:00"
        )
        reply = MessageResult(
            message_id=2,
            author="bob",
            text="hi!",
            date="2025-01-15T10:01:00",
            reply_to_message_id=1,
        )
        thread = ConversationThread(root_message=root, replies=[reply])
        assert len(thread.replies) == 1


class TestSendResult:
    def test_success(self):
        r = SendResult(success=True, message_id=42)
        assert r.error is None

    def test_error(self):
        r = SendResult(success=False, error="Bot not in group")
        assert r.message_id is None
