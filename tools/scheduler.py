"""Reminder/scheduler tools — reminder_create, reminder_list, reminder_cancel."""

from __future__ import annotations

import json
import re
import subprocess
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

from tools.registry import Tool, ToolRegistry


def _parse_trigger_time(trigger_time: str) -> tuple[Optional[str], Optional[str]]:
    """Parse natural language time to (cron_expr, human_readable).

    Returns (cron_expression, human_label) or (None, None) on parse failure.
    """
    t = trigger_time.lower().strip()
    now = datetime.now()

    # "in X minutes"
    m = re.search(r'in\s+(\d+)\s+minutes?', t)
    if m:
        target = now + timedelta(minutes=int(m.group(1)))
        cron = f"{target.minute} {target.hour} {target.day} {target.month} *"
        human = target.strftime("%-I:%M %p on %b %-d")
        return cron, human

    # "in X hours"
    m = re.search(r'in\s+(\d+)\s+hours?', t)
    if m:
        target = now + timedelta(hours=int(m.group(1)))
        cron = f"{target.minute} {target.hour} {target.day} {target.month} *"
        human = target.strftime("%-I:%M %p on %b %-d")
        return cron, human

    is_recurring = bool(re.search(
        r'every\s+day|daily|each\s+day|every\s+morning|every\s+evening|every\s+night',
        t
    ))

    # Parse time: "3pm", "3:30pm", "9am", "12pm", "noon", "midnight"
    hour: Optional[int] = None
    minute: int = 0

    time_match = re.search(r'(\d{1,2})(?::(\d{2}))?\s*(am|pm)', t)
    if time_match:
        hour = int(time_match.group(1))
        minute = int(time_match.group(2) or 0)
        meridiem = time_match.group(3)
        if meridiem == 'pm' and hour != 12:
            hour += 12
        elif meridiem == 'am' and hour == 12:
            hour = 0
    else:
        m24 = re.search(r'\b(\d{1,2}):(\d{2})\b', t)
        if m24:
            hour = int(m24.group(1))
            minute = int(m24.group(2))
        elif 'noon' in t:
            hour, minute = 12, 0
        elif 'midnight' in t:
            hour, minute = 0, 0

    if hour is None:
        return None, None

    if is_recurring:
        cron = f"{minute} {hour} * * *"
        time_str = now.replace(hour=hour, minute=minute).strftime("%-I:%M %p")
        human = f"{time_str} daily"
    else:
        target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if target <= now:
            target += timedelta(days=1)
        cron = f"{minute} {hour} {target.day} {target.month} *"
        human = target.strftime("%-I:%M %p on %b %-d")

    return cron, human


def _reminders_path() -> Path:
    p = Path("~/.hal/reminders.json").expanduser()
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def _load_reminders() -> list[dict]:
    p = _reminders_path()
    if not p.exists():
        return []
    try:
        with open(p) as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except (json.JSONDecodeError, OSError):
        return []


def _save_reminders(reminders: list[dict]) -> None:
    with open(_reminders_path(), "w") as f:
        json.dump(reminders, f, indent=2)


def _get_script_paths() -> tuple[str, str]:
    import sys
    python = sys.executable
    script = str(Path(__file__).parent.parent / "hal_remind.py")
    return python, script


async def _reminder_create(message: str, trigger_time: str) -> str:
    cron, human = _parse_trigger_time(trigger_time)
    if cron is None:
        return (
            f"[error] Could not parse trigger_time: {trigger_time!r}. "
            "Try formats like '3pm', '3pm daily', 'every day at 9am', 'in 30 minutes'."
        )

    reminder_id = str(uuid.uuid4())[:8]
    entry = {
        "id": reminder_id,
        "message": message,
        "cron": cron,
        "trigger_time_human": human,
        "trigger_time_raw": trigger_time,
        "created_at": datetime.now().isoformat(),
        "active": True,
    }

    reminders = _load_reminders()
    reminders.append(entry)
    _save_reminders(reminders)

    python, script = _get_script_paths()
    log_path = Path("~/.hal/remind.log").expanduser()
    cron_tag = f"hal-reminder-{reminder_id}"
    cron_line = f"{cron} {python} {script} {reminder_id} >> {log_path} 2>&1 # {cron_tag}"

    try:
        result = subprocess.run(
            ["bash", "-c", f'(crontab -l 2>/dev/null; echo "{cron_line}") | crontab -'],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if result.returncode != 0:
            return f"[error] Could not update crontab: {result.stderr.strip()}"
    except subprocess.TimeoutExpired:
        return "[error] crontab command timed out"
    except Exception as exc:
        return f"[error] {exc}"

    return f"Reminder set: {message} at {human} (id: {reminder_id})"


async def _reminder_list() -> str:
    reminders = _load_reminders()
    active = [r for r in reminders if r.get("active", True)]
    if not active:
        return "No active reminders."
    lines = [f"{len(active)} active reminder(s):"]
    for i, r in enumerate(active, 1):
        lines.append(f"  {i}. {r['message']} — {r['trigger_time_human']} (id: {r['id']})")
    return "\n".join(lines)


async def _reminder_cancel(reminder_id: str) -> str:
    reminders = _load_reminders()
    found = False
    for r in reminders:
        if r["id"] == reminder_id:
            r["active"] = False
            found = True
            break
    if not found:
        return f"[error] Reminder {reminder_id!r} not found."
    _save_reminders(reminders)

    try:
        result = subprocess.run(
            ["bash", "-c",
             f"crontab -l 2>/dev/null | grep -v 'hal-reminder-{reminder_id}' | crontab -"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if result.returncode != 0:
            return (
                f"[warning] Reminder marked cancelled in JSON but crontab update failed: "
                f"{result.stderr.strip()}"
            )
    except Exception as exc:
        return f"[warning] Reminder marked cancelled in JSON but crontab error: {exc}"

    return f"Reminder {reminder_id!r} cancelled."


def register_scheduler_tools(registry: ToolRegistry) -> None:
    registry.register(Tool(
        name="reminder_create",
        description=(
            "Create a reminder that fires at a specified time. "
            "Saves to ~/.hal/reminders.json and schedules a cron job. "
            "trigger_time examples: '3pm', 'every day at 9am', 'in 30 minutes', '3pm daily'."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "message": {
                    "type": "string",
                    "description": "What to remind the user about.",
                },
                "trigger_time": {
                    "type": "string",
                    "description": (
                        "When to trigger. Examples: '3pm', 'every day at 9am', "
                        "'in 30 minutes', '12pm daily'."
                    ),
                },
            },
            "required": ["message", "trigger_time"],
        },
        fn=_reminder_create,
    ))

    registry.register(Tool(
        name="reminder_list",
        description="List all active reminders from ~/.hal/reminders.json.",
        input_schema={
            "type": "object",
            "properties": {},
            "required": [],
        },
        fn=_reminder_list,
    ))

    registry.register(Tool(
        name="reminder_cancel",
        description="Cancel an active reminder by its ID. Removes the cron job and marks it inactive.",
        input_schema={
            "type": "object",
            "properties": {
                "reminder_id": {
                    "type": "string",
                    "description": "The reminder ID to cancel (from reminder_list or reminder_create).",
                },
            },
            "required": ["reminder_id"],
        },
        fn=_reminder_cancel,
    ))
