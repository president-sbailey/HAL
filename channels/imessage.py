"""iMessage channel — AppleScript send + chat.db polling. Phase 2.

Requires Full Disk Access for Terminal.app:
  System Settings -> Privacy & Security -> Full Disk Access -> Terminal.app
"""

from __future__ import annotations

import asyncio
import logging
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from channels.base import Channel
from core.bus import Message, MessageBus

logger = logging.getLogger(__name__)

CHAT_DB = Path("~/Library/Messages/chat.db").expanduser()


class IMessageChannel(Channel):
    """Poll chat.db for new iMessages and send replies via AppleScript."""

    def __init__(
        self,
        bus: MessageBus,
        allowed_contacts: list[str] | None = None,
        poll_interval: int = 5,
    ) -> None:
        super().__init__(bus)
        self._allowed = set(c.lower() for c in (allowed_contacts or []))
        self._poll_interval = poll_interval
        self._last_rowid: int = 0
        self._running = False

    @property
    def name(self) -> str:
        return "imessage"

    async def start(self) -> None:
        if not CHAT_DB.exists():
            logger.error(
                "chat.db not found at %s. "
                "Grant Full Disk Access to Terminal.app and restart.", CHAT_DB
            )
            return
        self._running = True
        loop = asyncio.get_event_loop()
        self._last_rowid = await loop.run_in_executor(None, self._get_max_rowid)
        logger.info("iMessage channel started, polling every %ds", self._poll_interval)
        while self._running:
            await asyncio.sleep(self._poll_interval)
            await self._poll()

    async def stop(self) -> None:
        self._running = False

    def _get_max_rowid(self) -> int:
        try:
            con = sqlite3.connect(f"file:{CHAT_DB}?mode=ro", uri=True)
            cur = con.execute("SELECT MAX(ROWID) FROM message")
            row = cur.fetchone()
            con.close()
            return row[0] or 0
        except Exception:
            return 0

    def _fetch_new_messages(self) -> list[dict]:
        try:
            con = sqlite3.connect(f"file:{CHAT_DB}?mode=ro", uri=True)
            cur = con.execute(
                """
                SELECT m.ROWID, m.text, h.id, m.is_from_me, m.date
                FROM message m
                JOIN handle h ON m.handle_id = h.ROWID
                WHERE m.ROWID > ? AND m.is_from_me = 0 AND m.text IS NOT NULL
                ORDER BY m.ROWID ASC
                """,
                (self._last_rowid,),
            )
            rows = [
                {"rowid": r[0], "text": r[1], "handle": r[2],
                 "is_from_me": r[3], "date": r[4]}
                for r in cur.fetchall()
            ]
            con.close()
            return rows
        except Exception as exc:
            logger.error("chat.db read error: %s", exc)
            return []

    async def _poll(self) -> None:
        loop = asyncio.get_event_loop()
        rows = await loop.run_in_executor(None, self._fetch_new_messages)
        for row in rows:
            self._last_rowid = max(self._last_rowid, row["rowid"])
            handle = row["handle"].lower()
            if self._allowed and handle not in self._allowed:
                continue
            text = row["text"]
            if not text:
                continue

            # Capture handle in closure
            _h = row["handle"]

            async def reply_fn(response: str, h: str = _h) -> None:
                await self._send(h, response)

            msg = Message(
                text=text,
                channel=self.name,
                user_id=row["handle"],
                reply_fn=reply_fn,
            )
            await self._bus.put(msg)

    async def _send(self, handle: str, message: str) -> None:
        # Sanitize AppleScript string — escape backslash and double-quote
        safe_handle = handle.replace('"', '')
        safe_message = message.replace("\\", "\\\\").replace('"', '\\"')
        script = (
            'tell application "Messages"\n'
            '    set targetService to 1st service whose service type = iMessage\n'
            f'    set targetBuddy to buddy "{safe_handle}" of targetService\n'
            f'    send "{safe_message}" to targetBuddy\n'
            'end tell'
        )
        try:
            proc = await asyncio.create_subprocess_exec(
                "osascript", "-e", script,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            _, stderr = await proc.communicate()
            if proc.returncode != 0:
                logger.error("AppleScript error: %s", stderr.decode())
        except Exception as exc:
            logger.error("Failed to send iMessage: %s", exc)
