"""Gemini CLI agent — tool dispatch and 5-search memory protocol.

Backend: locally installed `gemini` CLI (already authenticated).
Tool calling: text-based JSON marker protocol.
Memory: 5-search runs in Python, injected as context before each Gemini call.
"""

from __future__ import annotations

import asyncio
import json
import re
import uuid
from typing import Any, Callable, Optional

from core.bus import Message, MessageBus
from core.config import HalConfig
from core.memory import Memory

TOOL_CALL_RE = re.compile(r'^TOOL_CALL:\s*(\{.+\})\s*$', re.MULTILINE)
TOOL_RESULT_RE = re.compile(r'^TOOL_RESULT:\s*\{.+\}\s*$', re.MULTILINE)


def _strip_internals(text: str) -> str:
    """Remove any leaked TOOL_CALL / TOOL_RESULT lines from the final response."""
    text = TOOL_CALL_RE.sub("", text)
    text = TOOL_RESULT_RE.sub("", text)
    return text.strip()

TOOL_PROTOCOL = """
TOOL CALLING PROTOCOL:
When you want to use a tool, output EXACTLY this on its own line (nothing else on that line):
TOOL_CALL: {"tool": "<name>", "args": {<json args>}}

After each tool call I will reply with the result and you continue.
Do NOT call a tool and give a final answer in the same turn.
"""

MEMORY_PROTOCOL = """
MEMORY CONTEXT (auto-retrieved before this message):
Use these memories to inform your response. If blocklist has entries, do NOT assist with those topics/people.
"""


class Agent:
    """Single consumer: reads Messages from bus, calls Gemini CLI, dispatches tools."""

    def __init__(
        self,
        config: HalConfig,
        memory: Memory,
        tool_registry: Any,
        bus: MessageBus,
    ) -> None:
        self._config = config
        self._memory = memory
        self._tools = tool_registry
        self._bus = bus
        self._session_id = str(uuid.uuid4())
        self._gemini_bin = "gemini"

    # ─── Main Loop ────────────────────────────────────────────────────────────

    async def run(self) -> None:
        """Consume messages from the bus forever."""
        while True:
            message = await self._bus.get()
            try:
                await self._handle(message)
            except Exception as exc:
                await message.reply(f"[error] {exc}")
            finally:
                self._bus.task_done()

    # ─── Handle Single Message ────────────────────────────────────────────────

    async def _handle(self, message: Message) -> None:
        message.session_id = self._session_id
        response_text = await self._process(message, stream_callback=None)
        await message.reply(response_text)

    async def _process(
        self,
        message: Message,
        stream_callback: Optional[Callable[[str], None]],
    ) -> str:
        # 1. Run 5-search protocol in Python
        memories = await self._run_5_searches(message.text)

        # 2. Get recent conversation history from memory
        history = await self._memory.get_conversation_context(
            channel_id=message.channel,
            user_id=message.user_id,
            n=self._config.memory.context_window,
        )

        # 3. Build full prompt with system + memories + history + user message
        prompt = self._build_prompt(message.text, history, memories)

        # 4. Call Gemini in a tool loop until final answer
        response_text = await self._gemini_loop(prompt, stream_callback)

        # 5. Store conversation turns in memory
        tags = f"channel:{message.channel},user:{message.user_id}"
        await self._memory.store(
            content=message.text,
            type="conversation",
            source=message.user_id,
            tags=tags,
            importance=3,
            session_id=self._session_id,
        )
        await self._memory.store(
            content=response_text,
            type="conversation",
            source="hal",
            tags=tags,
            importance=3,
            session_id=self._session_id,
        )
        return response_text

    # ─── 5-Search Protocol ────────────────────────────────────────────────────

    async def _run_5_searches(self, user_text: str) -> dict[str, list[dict]]:
        """Run 5 parallel semantic searches and return bucketed results."""
        words = user_text.split()
        topic = " ".join(words[:8])
        # Simple heuristic: first capitalised word as person name
        person = next(
            (w for w in words if w[0].isupper() and len(w) > 2),
            topic,
        )

        results = await asyncio.gather(
            self._memory.search(topic, limit=5),
            self._memory.search(person, type="blocklist", limit=5),
            self._memory.search(topic, type="instruction", limit=5),
            self._memory.search(topic, type="decision", limit=5),
            self._memory.search(person, type="conversation", limit=5),
        )

        return {
            "general":      results[0],
            "blocklist":    results[1],
            "instructions": results[2],
            "decisions":    results[3],
            "history":      results[4],
        }

    # ─── Prompt Builder ───────────────────────────────────────────────────────

    def _build_prompt(
        self,
        user_text: str,
        history: list[dict],
        memories: dict[str, list[dict]],
    ) -> str:
        parts: list[str] = []

        parts.append(self._config.claude.system_prompt.strip())
        parts.append(TOOL_PROTOCOL.strip())

        tool_defs = self._tools.claude_schemas()
        if tool_defs:
            parts.append("\nAVAILABLE TOOLS:")
            for t in tool_defs:
                parts.append(f"  {t['name']}: {t['description']}")

        has_memories = any(memories.values())
        if has_memories:
            parts.append(MEMORY_PROTOCOL.strip())
            for section, items in memories.items():
                if items:
                    parts.append(f"\n[{section.upper()}]")
                    for m in items:
                        score = m.get("_distance", "")
                        score_str = f" (sim:{score:.2f})" if isinstance(score, float) else ""
                        parts.append(
                            f"  [{m['type']}|imp:{m['importance']}|src:{m['source']}{score_str}] "
                            f"{m['content'][:200]}"
                        )

        if history:
            parts.append("\nCONVERSATION HISTORY:")
            for msg in history:
                role = "User" if msg["role"] == "user" else "Hal"
                parts.append(f"  {role}: {msg['content'][:300]}")

        parts.append(f"\nUser: {user_text}")
        parts.append("Hal:")

        return "\n".join(parts)

    # ─── Gemini CLI Call ──────────────────────────────────────────────────────

    async def _call_gemini(self, prompt: str, timeout: int = 120) -> str:
        """Invoke gemini -p and return assistant response text."""
        proc = await asyncio.create_subprocess_exec(
            self._gemini_bin,
            "-p", prompt,
            "--output-format", "stream-json",
            stdin=asyncio.subprocess.DEVNULL,   # critical: Textual owns the terminal
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.communicate()
            return f"[gemini error] timed out after {timeout}s"

        output = stdout.decode(errors="replace")

        # Accumulate ALL assistant message chunks — stream-json emits multiple
        # delta events; returning on the first one gives a truncated response.
        content_parts: list[str] = []
        for line in output.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if event.get("type") == "message" and event.get("role") == "assistant":
                content_parts.append(event.get("content", ""))

        if content_parts:
            return "".join(content_parts)

        err = stderr.decode(errors="replace").strip()
        if err and proc.returncode != 0:
            return f"[gemini error] {err}"
        return output.strip()

    # ─── Tool Loop ────────────────────────────────────────────────────────────

    async def _gemini_loop(
        self,
        prompt: str,
        stream_callback: Optional[Callable[[str], None]],
        max_rounds: int = 8,
    ) -> str:
        """Iterate Gemini calls until no tool calls remain in the response."""
        current_prompt = prompt

        for _ in range(max_rounds):
            response = await self._call_gemini(current_prompt)
            tool_calls = TOOL_CALL_RE.findall(response)

            if not tool_calls:
                final = _strip_internals(response)
                if stream_callback:
                    stream_callback(final)
                return final

            # Execute each tool, collect results
            tool_result_lines: list[str] = []
            for raw_json in tool_calls:
                tool_name = ""
                try:
                    call = json.loads(raw_json)
                    tool_name = call.get("tool", "")
                    tool_args = call.get("args", {})
                    result = await self._dispatch_tool(tool_name, tool_args)
                except Exception as exc:
                    result = f"[tool parse error] {exc}"

                tool_result_lines.append(
                    f"TOOL_RESULT: {json.dumps({'tool': tool_name, 'result': str(result)})}"
                )

            # Extend prompt with assistant turn + results and loop
            current_prompt = (
                current_prompt
                + "\n" + response
                + "\n" + "\n".join(tool_result_lines)
                + "\nHal:"
            )

        # Max rounds hit — return whatever the last response was, cleaned up
        final = _strip_internals(response)
        if stream_callback:
            stream_callback(final)
        return final

    # ─── Tool Dispatch ────────────────────────────────────────────────────────

    async def _dispatch_tool(self, name: str, input_data: dict) -> Any:
        try:
            return await self._tools.call(name, input_data)
        except Exception as exc:
            return f"[tool error: {name}] {exc}"

    # ─── Streaming Entry Point (for TUI) ─────────────────────────────────────

    async def handle_streaming(
        self,
        message: Message,
        stream_callback: Callable[[str], None],
        done_callback: Optional[Callable[[], None]] = None,
    ) -> str:
        """Handle a message with streaming output. Used by TUI channel."""
        message.session_id = self._session_id
        response_text = await self._process(message, stream_callback=stream_callback)
        if done_callback:
            done_callback()
        return response_text
