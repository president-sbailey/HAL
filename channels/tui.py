"""Textual TUI channel — Phase 1 primary frontend."""

from __future__ import annotations

import asyncio
import uuid
from typing import TYPE_CHECKING, Callable, Optional

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import ScrollableContainer, Vertical
from textual.css.query import NoMatches
from textual.reactive import reactive
from textual.widget import Widget
from textual.widgets import Footer, Header, Input, Label, Static

if TYPE_CHECKING:
    from core.agent import Agent
    from core.memory import Memory


# ─── CSS ─────────────────────────────────────────────────────────────────────

CSS = """
Screen {
    background: $surface;
}

#chat-container {
    height: 1fr;
    overflow-y: auto;
    padding: 0 1;
}

MessageBubble {
    height: auto;
    width: 100%;
    margin-bottom: 0;
}

MessageBubble .bubble-header {
    height: auto;
    text-style: bold;
    color: $text-muted;
    padding: 0 1;
}

MessageBubble .bubble-inner {
    height: auto;
    padding: 0 2;
}

MessageBubble.user .bubble-header {
    text-align: right;
}

MessageBubble.user .bubble-inner {
    background: $primary-darken-2;
    color: $text;
    margin-left: 8;
    padding: 0 2 1 2;
    border-bottom: solid $primary;
}

MessageBubble.hal .bubble-inner {
    background: $surface-darken-1;
    color: $text;
    margin-right: 8;
    padding: 0 2 1 2;
    border-bottom: solid $accent;
}

#status-bar {
    background: $surface-darken-2;
    color: $text-muted;
    height: 1;
    padding: 0 2;
    text-align: right;
}

#input-row {
    height: 3;
    padding: 0 1;
}

#user-input {
    width: 1fr;
}
"""


# ─── Widgets ─────────────────────────────────────────────────────────────────

class MessageBubble(Widget):
    """A single chat message bubble."""

    DEFAULT_CSS = ""

    def __init__(self, author: str, text: str = "", is_hal: bool = False) -> None:
        super().__init__(classes="hal" if is_hal else "user")
        self._author = author
        self._text = text
        self._is_hal = is_hal

    def compose(self) -> ComposeResult:
        yield Label(f" {self._author} ", classes="bubble-header")
        yield Static(self._text or "", classes="bubble-inner", markup=False)

    def update_text(self, text: str) -> None:
        try:
            self.query_one(".bubble-inner", Static).update(text)
        except NoMatches:
            pass


class StatusBar(Label):
    """Status bar showing memory count and session state."""

    memory_count: reactive[int] = reactive(0)
    status: reactive[str] = reactive("idle")

    def render(self) -> str:
        return f"Hal  ·  {self.memory_count} memories  ·  {self.status}"


# ─── Main App ─────────────────────────────────────────────────────────────────

class HalApp(App):
    """Textual TUI application for Hal."""

    CSS = CSS

    BINDINGS = [
        Binding("ctrl+c", "quit", "Quit"),
        Binding("escape", "quit", "Quit"),
        Binding("ctrl+l", "clear_chat", "Clear chat"),
    ]

    def __init__(self, agent: "Agent", memory: "Memory") -> None:
        super().__init__()
        self._agent = agent
        self._memory = memory
        self._session_id = str(uuid.uuid4())

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with ScrollableContainer(id="chat-container"):
            pass
        yield StatusBar(id="status-bar")
        with Vertical(id="input-row"):
            yield Input(
                placeholder="Type a message... (Enter to send, Ctrl+C to quit)",
                id="user-input",
            )
        yield Footer()

    async def on_mount(self) -> None:
        self.query_one("#user-input", Input).focus()
        await self._refresh_status()

    async def _refresh_status(self) -> None:
        count = await self._memory.count()
        bar = self.query_one("#status-bar", StatusBar)
        bar.memory_count = count

    def action_clear_chat(self) -> None:
        container = self.query_one("#chat-container", ScrollableContainer)
        for child in list(container.children):
            child.remove()

    async def on_input_submitted(self, event: Input.Submitted) -> None:
        text = event.value.strip()
        if not text:
            return

        input_widget = self.query_one("#user-input", Input)
        input_widget.value = ""

        container = self.query_one("#chat-container", ScrollableContainer)

        # Add user bubble
        user_bubble = MessageBubble("You", text, is_hal=False)
        await container.mount(user_bubble)

        # Add thinking bubble
        hal_bubble = MessageBubble("Hal", "thinking...", is_hal=True)
        await container.mount(hal_bubble)
        container.scroll_end(animate=False)

        # Update status
        bar = self.query_one("#status-bar", StatusBar)
        bar.status = "thinking"

        # Create message and dispatch
        from core.bus import Message

        full_text: list[str] = []

        def stream_callback(chunk: str) -> None:
            # Called from within the event loop (not a thread), so update directly
            full_text.append(chunk)
            hal_bubble.update_text("".join(full_text))
            container.scroll_end(animate=False)

        async def _run() -> None:
            await self._agent.handle_streaming(
                message=Message(
                    text=text,
                    channel="tui",
                    user_id="shane",
                    session_id=self._session_id,
                ),
                stream_callback=stream_callback,
            )
            bar.status = "idle"
            await self._refresh_status()
            container.scroll_end(animate=False)

        asyncio.create_task(_run())
