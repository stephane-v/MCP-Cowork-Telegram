"""Pydantic models for Telegram messages and group info."""

from datetime import datetime

from pydantic import BaseModel, Field


class TelegramMessage(BaseModel):
    """A single Telegram message stored in the database."""

    message_id: int
    chat_id: int
    user_id: int | None = None
    username: str | None = None
    first_name: str | None = None
    text: str | None = None
    date: datetime
    reply_to_message_id: int | None = None
    message_type: str = "text"
    raw_json: str | None = None


class MessageResult(BaseModel):
    """Message returned by MCP tools."""

    message_id: int
    author: str
    text: str | None = None
    date: str
    reply_to_message_id: int | None = None
    message_type: str = "text"


class GroupInfo(BaseModel):
    """Telegram group metadata."""

    chat_id: int
    title: str
    description: str | None = None
    member_count: int | None = None


class UserActivity(BaseModel):
    """Summary of a user's activity in the group."""

    username: str
    message_count: int
    last_active: str | None = None
    frequent_words: list[str] = Field(default_factory=list)


class ConversationThread(BaseModel):
    """A thread of messages linked by reply_to."""

    root_message: MessageResult
    replies: list[MessageResult] = Field(default_factory=list)


class SendResult(BaseModel):
    """Result of sending a message."""

    success: bool
    message_id: int | None = None
    error: str | None = None
