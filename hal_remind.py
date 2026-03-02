#!/usr/bin/env python3
"""Sub-agent script invoked by cron when a reminder fires.

Usage: python hal_remind.py <reminder_id>
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

# ── Fix PATH immediately — cron runs with /usr/bin:/bin only ──────────────────
# Must happen before any subprocess calls (gemini CLI lives in /opt/homebrew/bin)
for _p in ("/opt/homebrew/bin", "/usr/local/bin", str(Path.home() / ".local/bin")):
    if os.path.isdir(_p) and _p not in os.environ.get("PATH", "").split(":"):
        os.environ["PATH"] = f"{_p}:{os.environ.get('PATH', '')}"

# Ensure project root is on sys.path when invoked directly by cron
sys.path.insert(0, str(Path(__file__).parent))

from core.config import load_config
from core.memory import Memory
from core.agent import Agent
from core.bus import Message, MessageBus
from tools.registry import ToolRegistry
from tools.shell import register_shell
from tools.files import register_files
from tools.memdb_tool import register_memdb


def _load_reminder(reminder_id: str) -> dict | None:
    p = Path("~/.hal/reminders.json").expanduser()
    if not p.exists():
        return None
    try:
        with open(p) as f:
            reminders = json.load(f)
        for r in reminders:
            if r.get("id") == reminder_id:
                return r
    except Exception:
        pass
    return None


def _notify(title: str, body: str) -> None:
    # Use launchctl asuser so osascript reaches the logged-in GUI session.
    # Plain osascript from cron has no display connection and silently fails.
    safe_body = body.replace('"', '\\"')
    safe_title = title.replace('"', '\\"')
    uid = os.getuid()
    try:
        subprocess.run(
            [
                "launchctl", "asuser", str(uid),
                "/usr/bin/osascript", "-e",
                f'display notification "{safe_body}" with title "{safe_title}"',
            ],
            timeout=10,
            capture_output=True,
        )
    except Exception:
        pass


async def _run(reminder_id: str) -> None:
    reminder = _load_reminder(reminder_id)
    if reminder is None:
        print(f"[hal_remind] ERROR: Reminder {reminder_id!r} not found in ~/.hal/reminders.json",
              file=sys.stderr)
        sys.exit(1)

    msg_text = reminder["message"]
    print(f"[hal_remind] REMINDER FIRED: {msg_text}")
    _notify("HAL Reminder", msg_text)

    config = load_config()
    memory = Memory(
        db_path=config.memory.resolved_db_path(),
        model_name=config.embedding.model,
    )
    await memory.connect()

    registry = ToolRegistry()
    if config.tools.shell.enabled:
        register_shell(registry, timeout=config.tools.shell.timeout)
    if config.tools.files.enabled:
        register_files(registry, allowed_paths=config.tools.files.allowed_paths or None)
    register_memdb(registry, memory)

    bus = MessageBus()
    agent = Agent(config=config, memory=memory, tool_registry=registry, bus=bus)

    message = Message(
        text=(
            f"REMINDER FIRED: {msg_text}. "
            "Take any appropriate automated actions and log this reminder was handled."
        ),
        channel="cron",
        user_id="system",
    )

    response = await agent.handle_streaming(message, stream_callback=lambda _: None)
    print(f"[hal_remind] Agent response: {response}")

    await memory.store(
        content=f"Reminder handled: {msg_text}",
        type="reminder",
        source="hal_remind",
        tags=f"reminder_id:{reminder_id}",
        importance=5,
    )
    print("[hal_remind] Memory stored. Done.")


def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: python hal_remind.py <reminder_id>", file=sys.stderr)
        sys.exit(1)
    asyncio.run(_run(sys.argv[1]))


if __name__ == "__main__":
    main()
