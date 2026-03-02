"""Hal-facing memdb tools: memdb_store only.

memdb_search is intentionally NOT registered here — the 5-search protocol
runs in Python (core/agent.py:_run_5_searches) and results are injected as
MEMORY CONTEXT before every Gemini call. Gemini should never call memdb_search.
"""

from __future__ import annotations

from typing import Optional

from core.memory import Memory
from tools.registry import Tool, ToolRegistry


def register_memdb(registry: ToolRegistry, memory: Memory) -> None:
    async def _store(
        content: str,
        type: str,
        source: str = "hal",
        tags: str = "",
        importance: int = 5,
        expires_at: Optional[str] = None,
    ) -> str:
        record_id = await memory.store(
            content=content,
            type=type,
            source=source,
            tags=tags,
            importance=importance,
            expires_at=expires_at,
        )
        return f"[memdb] Stored memory {record_id} (type={type}, importance={importance})"

    registry.register(Tool(
        name="memdb_store",
        description=(
            "Store a memory in semantic memory. "
            "ENCODE DEEPLY: content must answer WHO/WHAT/WHEN/WHY/NEXT. "
            "Types: fact | instruction | decision | commitment | conversation | blocklist. "
            "Importance: 1-3 routine, 4-6 useful, 7-8 important, 9-10 CRITICAL."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "content": {
                    "type": "string",
                    "description": (
                        "Deep-encoded memory answering WHO/WHAT/WHEN/WHY/NEXT. "
                        "Must be specific and actionable, not vague."
                    ),
                },
                "type": {
                    "type": "string",
                    "description": "fact | instruction | decision | commitment | conversation | blocklist",
                },
                "source": {
                    "type": "string",
                    "description": "Who provided this: shane | dylan | hal | system | email",
                    "default": "hal",
                },
                "tags": {
                    "type": "string",
                    "description": "Comma-separated tags for filtering.",
                },
                "importance": {
                    "type": "integer",
                    "description": "1-10 importance scale.",
                    "default": 5,
                },
                "expires_at": {
                    "type": "string",
                    "description": "ISO 8601 expiry date, or omit for permanent.",
                },
            },
            "required": ["content", "type"],
        },
        fn=_store,
    ))
