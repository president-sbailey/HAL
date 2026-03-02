"""Clipboard tool — macOS pbcopy/pbpaste wrappers."""

from __future__ import annotations

import asyncio

from tools.registry import Tool, ToolRegistry


async def clipboard_read() -> str:
    """Read current clipboard via pbpaste."""
    try:
        proc = await asyncio.create_subprocess_exec(
            "pbpaste",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, _ = await proc.communicate()
        return stdout.decode(errors="replace")
    except Exception as exc:
        return f"[clipboard error] {exc}"


async def clipboard_write(text: str) -> str:
    """Write text to clipboard via pbcopy."""
    try:
        proc = await asyncio.create_subprocess_exec(
            "pbcopy",
            stdin=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        _, stderr = await proc.communicate(input=text.encode())
        if proc.returncode != 0:
            return f"[clipboard error] pbcopy exit {proc.returncode}: {stderr.decode()}"
        return f"[ok] Copied {len(text)} chars to clipboard."
    except Exception as exc:
        return f"[clipboard error] {exc}"


def register_clipboard(registry: ToolRegistry) -> None:
    async def _read() -> str:
        return await clipboard_read()

    async def _write(text: str) -> str:
        return await clipboard_write(text)

    registry.register(Tool(
        name="clipboard_read",
        description="Read the current macOS clipboard contents.",
        input_schema={
            "type": "object",
            "properties": {},
            "required": [],
        },
        fn=_read,
    ))

    registry.register(Tool(
        name="clipboard_write",
        description="Write text to the macOS clipboard.",
        input_schema={
            "type": "object",
            "properties": {
                "text": {
                    "type": "string",
                    "description": "Text to copy to clipboard.",
                },
            },
            "required": ["text"],
        },
        fn=_write,
    ))
