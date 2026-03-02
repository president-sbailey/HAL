"""Asyncio Queue message bus for Hal."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Awaitable, Callable, Optional


@dataclass
class Message:
    """A message flowing through the Hal bus."""

    text: str
    channel: str                          # "tui", "telegram", "imessage", "terminal"
    user_id: str = "shane"                # identifier for the sender
    session_id: Optional[str] = None      # set by agent on first message
    reply_fn: Optional[Callable[[str], Awaitable[None]]] = field(
        default=None, repr=False
    )

    async def reply(self, text: str) -> None:
        if self.reply_fn:
            await self.reply_fn(text)


class MessageBus:
    """Single asyncio.Queue wrapping the inter-component message bus."""

    def __init__(self) -> None:
        self._queue: asyncio.Queue[Message] = asyncio.Queue()

    async def put(self, message: Message) -> None:
        await self._queue.put(message)

    async def get(self) -> Message:
        return await self._queue.get()

    def task_done(self) -> None:
        self._queue.task_done()

    def qsize(self) -> int:
        return self._queue.qsize()
