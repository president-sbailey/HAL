"""File system tools — read, write, and search files."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

import aiofiles

from tools.registry import Tool, ToolRegistry


async def file_read(path: str, allowed_paths: list[str] | None = None) -> str:
    resolved = Path(path).expanduser().resolve()
    if allowed_paths:
        allowed = [Path(p).expanduser().resolve() for p in allowed_paths]
        if not any(str(resolved).startswith(str(a)) for a in allowed):
            return f"[error] Path {path!r} is not in the allowed list."
    try:
        async with aiofiles.open(resolved, "r", errors="replace") as f:
            content = await f.read()
        if len(content) > 50_000:
            content = content[:50_000] + f"\n... [truncated at 50000 chars]"
        return content
    except Exception as exc:
        return f"[error] {exc}"


async def file_write(path: str, content: str,
                     allowed_paths: list[str] | None = None) -> str:
    resolved = Path(path).expanduser().resolve()
    if allowed_paths:
        allowed = [Path(p).expanduser().resolve() for p in allowed_paths]
        if not any(str(resolved).startswith(str(a)) for a in allowed):
            return f"[error] Path {path!r} is not in the allowed list."
    try:
        resolved.parent.mkdir(parents=True, exist_ok=True)
        async with aiofiles.open(resolved, "w") as f:
            await f.write(content)
        return f"[ok] Written {len(content)} chars to {resolved}"
    except Exception as exc:
        return f"[error] {exc}"


async def file_list(directory: str) -> str:
    try:
        p = Path(directory).expanduser()
        entries = sorted(p.iterdir(), key=lambda x: (x.is_file(), x.name))
        lines = []
        for entry in entries:
            prefix = "  " if entry.is_file() else "D "
            lines.append(f"{prefix}{entry.name}")
        return "\n".join(lines) if lines else "(empty directory)"
    except Exception as exc:
        return f"[error] {exc}"


def register_files(registry: ToolRegistry, allowed_paths: list[str] | None = None) -> None:
    async def _read(path: str) -> str:
        return await file_read(path, allowed_paths)

    async def _write(path: str, content: str) -> str:
        return await file_write(path, content, allowed_paths)

    async def _list(directory: str = ".") -> str:
        return await file_list(directory)

    registry.register(Tool(
        name="file_read",
        description="Read the contents of a file from disk.",
        input_schema={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Absolute or ~ path to file."},
            },
            "required": ["path"],
        },
        fn=_read,
    ))

    registry.register(Tool(
        name="file_write",
        description="Write content to a file on disk (creates parent directories if needed).",
        input_schema={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Absolute or ~ path to write."},
                "content": {"type": "string", "description": "Content to write."},
            },
            "required": ["path", "content"],
        },
        fn=_write,
    ))

    registry.register(Tool(
        name="file_list",
        description="List files and directories in a directory.",
        input_schema={
            "type": "object",
            "properties": {
                "directory": {
                    "type": "string",
                    "description": "Path to directory. Defaults to current directory.",
                },
            },
            "required": [],
        },
        fn=_list,
    ))
