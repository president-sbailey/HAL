"""Telegram channel — python-telegram-bot (async). Phase 2."""

from __future__ import annotations

import asyncio
import logging

from channels.base import Channel
from core.bus import Message, MessageBus

logger = logging.getLogger(__name__)


class TelegramChannel(Channel):
    """Receive and send Telegram messages via bot API."""

    def __init__(
        self,
        bus: MessageBus,
        bot_token: str,
        allowed_users: list[int] | None = None,
    ) -> None:
        super().__init__(bus)
        self._token = bot_token
        self._allowed_users = set(allowed_users or [])
        self._app: object | None = None

    @property
    def name(self) -> str:
        return "telegram"

    async def start(self) -> None:
        from telegram import Update
        from telegram.ext import Application, MessageHandler, filters

        app = Application.builder().token(self._token).build()

        async def _handle(update: Update, context: object) -> None:
            if not update.message or not update.effective_user:
                return
            user_id = update.effective_user.id
            if self._allowed_users and user_id not in self._allowed_users:
                await update.message.reply_text("Unauthorized.")
                return

            text = update.message.text or ""
            user_str = str(user_id)

            async def reply_fn(response: str) -> None:
                # Telegram max message length is 4096
                for chunk in _split(response, 4096):
                    await update.message.reply_text(chunk)

            msg = Message(
                text=text,
                channel=self.name,
                user_id=user_str,
                reply_fn=reply_fn,
            )
            await self._bus.put(msg)

        app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, _handle))
        self._app = app

        logger.info("Starting Telegram bot...")
        await app.initialize()
        await app.start()
        await app.updater.start_polling()

    async def stop(self) -> None:
        if self._app:
            await self._app.updater.stop()
            await self._app.stop()
            await self._app.shutdown()


def _split(text: str, max_len: int) -> list[str]:
    """Split text into chunks of at most max_len characters."""
    chunks = []
    while text:
        chunks.append(text[:max_len])
        text = text[max_len:]
    return chunks
