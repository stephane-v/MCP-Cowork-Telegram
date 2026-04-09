"""SQLite database layer for storing and querying Telegram messages."""

import json
import os
from collections import Counter
from datetime import datetime, timedelta, timezone

import aiosqlite

from .models import (
    ConversationThread,
    MessageResult,
    TelegramMessage,
    UserActivity,
)

DB_PATH = os.environ.get("DB_PATH", "./data/messages.db")
RETENTION_DAYS = int(os.environ.get("RETENTION_DAYS", "30"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY,
    message_id INTEGER UNIQUE NOT NULL,
    chat_id INTEGER NOT NULL,
    user_id INTEGER,
    username TEXT,
    first_name TEXT,
    text TEXT,
    date TEXT NOT NULL,
    reply_to_message_id INTEGER,
    message_type TEXT DEFAULT 'text',
    raw_json TEXT,
    created_at TEXT DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_messages_date ON messages(date);
CREATE INDEX IF NOT EXISTS idx_messages_user ON messages(username);
CREATE INDEX IF NOT EXISTS idx_messages_reply ON messages(reply_to_message_id);
"""

FTS_SCHEMA = """
CREATE VIRTUAL TABLE IF NOT EXISTS messages_fts USING fts5(
    text,
    content=messages,
    content_rowid=id
);

CREATE TRIGGER IF NOT EXISTS messages_ai AFTER INSERT ON messages BEGIN
    INSERT INTO messages_fts(rowid, text) VALUES (new.id, new.text);
END;

CREATE TRIGGER IF NOT EXISTS messages_ad AFTER DELETE ON messages BEGIN
    INSERT INTO messages_fts(messages_fts, rowid, text) VALUES('delete', old.id, old.text);
END;

CREATE TRIGGER IF NOT EXISTS messages_au AFTER UPDATE ON messages BEGIN
    INSERT INTO messages_fts(messages_fts, rowid, text) VALUES('delete', old.id, old.text);
    INSERT INTO messages_fts(rowid, text) VALUES (new.id, new.text);
END;
"""


def _msg_to_result(row: aiosqlite.Row) -> MessageResult:
    """Convert a database row to a MessageResult."""
    author = row["username"] or row["first_name"] or f"user_{row['user_id']}"
    return MessageResult(
        message_id=row["message_id"],
        author=author,
        text=row["text"],
        date=row["date"],
        reply_to_message_id=row["reply_to_message_id"],
        message_type=row["message_type"],
    )


async def init_db(db_path: str | None = None) -> str:
    """Initialize the database schema. Returns the resolved db path."""
    path = db_path or DB_PATH
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    async with aiosqlite.connect(path) as db:
        await db.executescript(SCHEMA)
        await db.executescript(FTS_SCHEMA)
        await db.commit()
    return path


async def insert_message(msg: TelegramMessage, db_path: str | None = None) -> None:
    """Insert a message into the database, ignoring duplicates."""
    path = db_path or DB_PATH
    async with aiosqlite.connect(path) as db:
        await db.execute(
            """INSERT OR IGNORE INTO messages
               (message_id, chat_id, user_id, username, first_name, text,
                date, reply_to_message_id, message_type, raw_json)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                msg.message_id,
                msg.chat_id,
                msg.user_id,
                msg.username,
                msg.first_name,
                msg.text,
                msg.date.isoformat(),
                msg.reply_to_message_id,
                msg.message_type,
                msg.raw_json,
            ),
        )
        await db.commit()


async def get_recent_messages(
    limit: int = 50, db_path: str | None = None
) -> list[MessageResult]:
    """Get the N most recent messages."""
    path = db_path or DB_PATH
    async with aiosqlite.connect(path) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            "SELECT * FROM messages ORDER BY date DESC LIMIT ?", (min(limit, 200),)
        )
        rows = await cursor.fetchall()
    return [_msg_to_result(r) for r in reversed(rows)]


async def search_messages(
    query: str,
    limit: int = 20,
    from_user: str | None = None,
    db_path: str | None = None,
) -> list[MessageResult]:
    """Full-text search across messages."""
    path = db_path or DB_PATH
    async with aiosqlite.connect(path) as db:
        db.row_factory = aiosqlite.Row
        if from_user:
            cursor = await db.execute(
                """SELECT m.* FROM messages m
                   JOIN messages_fts fts ON m.id = fts.rowid
                   WHERE messages_fts MATCH ? AND m.username = ?
                   ORDER BY fts.rank
                   LIMIT ?""",
                (query, from_user, limit),
            )
        else:
            cursor = await db.execute(
                """SELECT m.* FROM messages m
                   JOIN messages_fts fts ON m.id = fts.rowid
                   WHERE messages_fts MATCH ?
                   ORDER BY fts.rank
                   LIMIT ?""",
                (query, limit),
            )
        rows = await cursor.fetchall()
    return [_msg_to_result(r) for r in rows]


async def get_messages_since(
    since: datetime, limit: int = 100, db_path: str | None = None
) -> list[MessageResult]:
    """Get messages since a given datetime."""
    path = db_path or DB_PATH
    async with aiosqlite.connect(path) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            """SELECT * FROM messages
               WHERE date >= ?
               ORDER BY date ASC
               LIMIT ?""",
            (since.isoformat(), min(limit, 200)),
        )
        rows = await cursor.fetchall()
    return [_msg_to_result(r) for r in rows]


async def get_user_activity(
    username: str, days: int = 7, db_path: str | None = None
) -> UserActivity:
    """Get activity summary for a user."""
    path = db_path or DB_PATH
    since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    async with aiosqlite.connect(path) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            """SELECT COUNT(*) as cnt FROM messages
               WHERE username = ? AND date >= ?""",
            (username, since),
        )
        row = await cursor.fetchone()
        count = row["cnt"] if row else 0

        cursor = await db.execute(
            """SELECT date FROM messages
               WHERE username = ?
               ORDER BY date DESC LIMIT 1""",
            (username,),
        )
        last = await cursor.fetchone()
        last_active = last["date"] if last else None

        cursor = await db.execute(
            """SELECT text FROM messages
               WHERE username = ? AND date >= ? AND text IS NOT NULL""",
            (username, since),
        )
        texts = await cursor.fetchall()

    words: Counter[str] = Counter()
    for t in texts:
        for word in (t["text"] or "").lower().split():
            if len(word) > 3:
                words[word] += 1
    frequent = [w for w, _ in words.most_common(10)]

    return UserActivity(
        username=username,
        message_count=count,
        last_active=last_active,
        frequent_words=frequent,
    )


async def get_conversation_threads(
    limit: int = 10, db_path: str | None = None
) -> list[ConversationThread]:
    """Get recent conversation threads based on reply_to chains."""
    path = db_path or DB_PATH
    async with aiosqlite.connect(path) as db:
        db.row_factory = aiosqlite.Row
        # Find root messages that have replies
        cursor = await db.execute(
            """SELECT DISTINCT m.* FROM messages m
               WHERE m.message_id IN (
                   SELECT reply_to_message_id FROM messages
                   WHERE reply_to_message_id IS NOT NULL
               )
               ORDER BY m.date DESC
               LIMIT ?""",
            (limit,),
        )
        roots = await cursor.fetchall()

        threads = []
        for root in roots:
            cursor = await db.execute(
                """SELECT * FROM messages
                   WHERE reply_to_message_id = ?
                   ORDER BY date ASC""",
                (root["message_id"],),
            )
            replies = await cursor.fetchall()
            threads.append(
                ConversationThread(
                    root_message=_msg_to_result(root),
                    replies=[_msg_to_result(r) for r in replies],
                )
            )
    return threads


async def get_group_summary(db_path: str | None = None) -> dict:
    """Get a summary of group activity for the MCP resource."""
    path = db_path or DB_PATH
    today = datetime.now(timezone.utc).date().isoformat()
    async with aiosqlite.connect(path) as db:
        db.row_factory = aiosqlite.Row
        # Last message
        cursor = await db.execute(
            "SELECT * FROM messages ORDER BY date DESC LIMIT 1"
        )
        last = await cursor.fetchone()

        # Messages today
        cursor = await db.execute(
            "SELECT COUNT(*) as cnt FROM messages WHERE date >= ?",
            (today,),
        )
        today_row = await cursor.fetchone()

        # Active users today
        cursor = await db.execute(
            """SELECT DISTINCT COALESCE(username, first_name) as name
               FROM messages WHERE date >= ?""",
            (today,),
        )
        active_users = await cursor.fetchall()

    return {
        "last_message": _msg_to_result(last).model_dump() if last else None,
        "messages_today": today_row["cnt"] if today_row else 0,
        "active_users_today": [u["name"] for u in active_users if u["name"]],
    }


async def cleanup_old_messages(db_path: str | None = None) -> int:
    """Delete messages older than RETENTION_DAYS. Returns count deleted."""
    path = db_path or DB_PATH
    cutoff = (
        datetime.now(timezone.utc) - timedelta(days=RETENTION_DAYS)
    ).isoformat()
    async with aiosqlite.connect(path) as db:
        cursor = await db.execute(
            "DELETE FROM messages WHERE date < ?", (cutoff,)
        )
        count = cursor.rowcount
        await db.commit()
    return count
