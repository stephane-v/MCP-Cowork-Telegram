"""Telegram bot client for polling messages from a group."""

import json
import logging
import os
from datetime import datetime, timezone

from telegram import Bot, Update
from telegram.ext import (
    Application,
    ContextTypes,
    MessageHandler,
    filters,
)

from .db import insert_message
from .models import TelegramMessage

logger = logging.getLogger(__name__)

BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
GROUP_ID = int(os.environ.get("TELEGRAM_GROUP_ID", "0"))


def _extract_message_type(message) -> str:
    """Determine the type of a Telegram message."""
    if message.photo:
        return "photo"
    if message.document:
        return "document"
    if message.video:
        return "video"
    if message.voice:
        return "voice"
    if message.audio:
        return "audio"
    if message.sticker:
        return "sticker"
    if message.location:
        return "location"
    return "text"


def _extract_text(message) -> str | None:
    """Extract text content from a message, including captions."""
    if message.text:
        return message.text
    if message.caption:
        return message.caption
    return None


async def _handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle incoming messages from the Telegram group."""
    message = update.effective_message
    if not message:
        return

    chat_id = message.chat_id
    if chat_id != GROUP_ID:
        logger.debug("Ignoring message from chat %d (expected %d)", chat_id, GROUP_ID)
        return

    user = message.from_user
    reply_to = message.reply_to_message

    msg = TelegramMessage(
        message_id=message.message_id,
        chat_id=chat_id,
        user_id=user.id if user else None,
        username=user.username if user else None,
        first_name=user.first_name if user else None,
        text=_extract_text(message),
        date=message.date.astimezone(timezone.utc),
        reply_to_message_id=reply_to.message_id if reply_to else None,
        message_type=_extract_message_type(message),
        raw_json=message.to_json(),
    )

    await insert_message(msg)
    logger.debug("Stored message %d from %s", msg.message_id, msg.username)


class TelegramClient:
    """Manages the Telegram bot polling lifecycle."""

    def __init__(self, token: str | None = None, group_id: int | None = None):
        self.token = token or BOT_TOKEN
        self.group_id = group_id or GROUP_ID
        self._app: Application | None = None

    async def start(self) -> None:
        """Start polling for messages."""
        if not self.token:
            raise ValueError("TELEGRAM_BOT_TOKEN is not set")
        if not self.group_id:
            raise ValueError("TELEGRAM_GROUP_ID is not set")

        self._app = (
            Application.builder()
            .token(self.token)
            .build()
        )

        # Capture all message types from the group
        self._app.add_handler(
            MessageHandler(filters.ALL, _handle_message)
        )

        logger.info("Starting Telegram polling for group %d", self.group_id)
        await self._app.initialize()
        await self._app.start()
        await self._app.updater.start_polling(drop_pending_updates=False)

    async def stop(self) -> None:
        """Stop polling."""
        if self._app:
            logger.info("Stopping Telegram polling")
            await self._app.updater.stop()
            await self._app.stop()
            await self._app.shutdown()

    async def verify_bot_in_group(self) -> bool:
        """Check that the bot is a member of the configured group."""
        try:
            bot = Bot(self.token)
            member = await bot.get_chat_member(self.group_id, (await bot.get_me()).id)
            return member.status in ("member", "administrator", "creator")
        except Exception as e:
            logger.error("Failed to verify bot membership: %s", e)
            return False

    async def get_group_info(self) -> dict:
        """Fetch group metadata from Telegram API."""
        bot = Bot(self.token)
        chat = await bot.get_chat(self.group_id)
        try:
            member_count = await chat.get_member_count()
        except Exception:
            member_count = None
        return {
            "chat_id": chat.id,
            "title": chat.title or "",
            "description": chat.description,
            "member_count": member_count,
        }

    async def send_message(
        self, text: str, reply_to_message_id: int | None = None
    ) -> dict:
        """Send a message to the group."""
        bot = Bot(self.token)
        msg = await bot.send_message(
            chat_id=self.group_id,
            text=text,
            reply_to_message_id=reply_to_message_id,
        )
        return {"success": True, "message_id": msg.message_id}
