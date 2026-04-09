"""MCP server for Telegram group bridge.

Entry point: python -m src.server
"""

import asyncio
import json
import logging
from datetime import datetime

from dotenv import load_dotenv
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import Resource, TextContent, Tool

from . import db
from .telegram_client import TelegramClient

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
)
logger = logging.getLogger("telegram-mcp")

server = Server("telegram-group")
telegram = TelegramClient()


# ── Tools ────────────────────────────────────────────────────────────────────


@server.list_tools()
async def list_tools() -> list[Tool]:
    return [
        Tool(
            name="get_recent_messages",
            description="Récupère les N derniers messages du groupe Telegram",
            inputSchema={
                "type": "object",
                "properties": {
                    "limit": {
                        "type": "integer",
                        "description": "Nombre de messages à récupérer (max 200)",
                        "default": 50,
                    }
                },
            },
        ),
        Tool(
            name="search_messages",
            description="Recherche full-text dans l'historique des messages du groupe",
            inputSchema={
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Termes de recherche",
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Nombre max de résultats",
                        "default": 20,
                    },
                    "from_user": {
                        "type": "string",
                        "description": "Filtrer par username (optionnel)",
                    },
                },
                "required": ["query"],
            },
        ),
        Tool(
            name="get_messages_since",
            description="Récupère les messages depuis une date/heure donnée",
            inputSchema={
                "type": "object",
                "properties": {
                    "since": {
                        "type": "string",
                        "description": "Date ISO 8601 (ex: 2025-01-15T10:00:00Z)",
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Nombre max de messages",
                        "default": 100,
                    },
                },
                "required": ["since"],
            },
        ),
        Tool(
            name="send_message",
            description="Envoie un message dans le groupe Telegram",
            inputSchema={
                "type": "object",
                "properties": {
                    "text": {
                        "type": "string",
                        "description": "Texte du message à envoyer",
                    },
                    "reply_to_message_id": {
                        "type": "integer",
                        "description": "ID du message auquel répondre (optionnel)",
                    },
                },
                "required": ["text"],
            },
        ),
        Tool(
            name="get_group_info",
            description="Récupère les infos du groupe (nom, membres, description)",
            inputSchema={
                "type": "object",
                "properties": {},
            },
        ),
        Tool(
            name="get_user_activity",
            description="Résumé de l'activité d'un utilisateur dans le groupe",
            inputSchema={
                "type": "object",
                "properties": {
                    "username": {
                        "type": "string",
                        "description": "Username Telegram (sans @)",
                    },
                    "days": {
                        "type": "integer",
                        "description": "Nombre de jours à analyser",
                        "default": 7,
                    },
                },
                "required": ["username"],
            },
        ),
        Tool(
            name="get_conversation_threads",
            description="Regroupe les messages en fils de conversation (basé sur les réponses)",
            inputSchema={
                "type": "object",
                "properties": {
                    "limit": {
                        "type": "integer",
                        "description": "Nombre de threads à récupérer",
                        "default": 10,
                    }
                },
            },
        ),
    ]


@server.call_tool()
async def call_tool(name: str, arguments: dict) -> list[TextContent]:
    try:
        result = await _dispatch_tool(name, arguments)
        return [TextContent(type="text", text=json.dumps(result, ensure_ascii=False, indent=2))]
    except Exception as e:
        logger.exception("Tool %s failed", name)
        return [TextContent(type="text", text=json.dumps({"error": str(e)}))]


async def _dispatch_tool(name: str, args: dict) -> object:
    match name:
        case "get_recent_messages":
            messages = await db.get_recent_messages(limit=args.get("limit", 50))
            return [m.model_dump() for m in messages]

        case "search_messages":
            messages = await db.search_messages(
                query=args["query"],
                limit=args.get("limit", 20),
                from_user=args.get("from_user"),
            )
            return [m.model_dump() for m in messages]

        case "get_messages_since":
            since = datetime.fromisoformat(args["since"])
            messages = await db.get_messages_since(
                since=since, limit=args.get("limit", 100)
            )
            return [m.model_dump() for m in messages]

        case "send_message":
            return await telegram.send_message(
                text=args["text"],
                reply_to_message_id=args.get("reply_to_message_id"),
            )

        case "get_group_info":
            return await telegram.get_group_info()

        case "get_user_activity":
            activity = await db.get_user_activity(
                username=args["username"], days=args.get("days", 7)
            )
            return activity.model_dump()

        case "get_conversation_threads":
            threads = await db.get_conversation_threads(
                limit=args.get("limit", 10)
            )
            return [
                {
                    "root": t.root_message.model_dump(),
                    "replies": [r.model_dump() for r in t.replies],
                }
                for t in threads
            ]

        case _:
            raise ValueError(f"Unknown tool: {name}")


# ── Resources ────────────────────────────────────────────────────────────────


@server.list_resources()
async def list_resources() -> list[Resource]:
    return [
        Resource(
            uri="telegram://group/summary",
            name="Group Summary",
            description="Résumé dynamique du groupe : dernier message, activité du jour, membres actifs",
            mimeType="application/json",
        )
    ]


@server.read_resource()
async def read_resource(uri: str) -> str:
    if str(uri) == "telegram://group/summary":
        summary = await db.get_group_summary()
        return json.dumps(summary, ensure_ascii=False, indent=2)
    raise ValueError(f"Unknown resource: {uri}")


# ── Lifecycle ────────────────────────────────────────────────────────────────


async def main() -> None:
    """Start the MCP server with Telegram polling in background."""
    logger.info("Initializing database...")
    await db.init_db()

    logger.info("Verifying bot membership in group...")
    if not await telegram.verify_bot_in_group():
        logger.warning(
            "Bot may not be a member of the configured group. "
            "Messages won't be captured until the bot joins the group."
        )

    logger.info("Starting Telegram polling...")
    await telegram.start()

    # Schedule periodic cleanup
    async def _cleanup_loop():
        while True:
            await asyncio.sleep(3600)  # every hour
            try:
                deleted = await db.cleanup_old_messages()
                if deleted:
                    logger.info("Cleaned up %d old messages", deleted)
            except Exception:
                logger.exception("Cleanup failed")

    asyncio.create_task(_cleanup_loop())

    logger.info("MCP server ready — listening on stdio")
    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, server.create_initialization_options())

    await telegram.stop()
