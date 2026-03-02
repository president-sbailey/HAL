"""Textual TUI channel — HAL 9000 aesthetic."""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Optional

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, ScrollableContainer, Vertical
from textual.css.query import NoMatches
from textual.widget import Widget
from textual.widgets import Input, Label, Static

if TYPE_CHECKING:
    from core.agent import Agent
    from core.memory import Memory


# Braille spinner — clinical, fast
_SPIN = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]


# ─── CSS ──────────────────────────────────────────────────────────────────────

CSS = """
/* ═══════════════════  H A L  T E R M I N A L  ═══════════════════ */

Screen {
    background: #03060C;
    color: #607080;
}

/* ─── Header ────────────────────────────────────────── */
HalHeader {
    height: 2;
    background: #06080F;
    border-bottom: solid #1A0808;
    padding: 0 3;
    content-align: left middle;
}

/* ─── Chat area ─────────────────────────────────────── */
#chat-container {
    height: 1fr;
    overflow-y: auto;
    padding: 1 2 1 2;
    background: #03060C;
}

.session-marker {
    height: 1;
    color: #0F1820;
    text-align: center;
    margin: 1 0;
}

/* ─── Message bubbles ───────────────────────────────── */
MessageBubble {
    height: auto;
    width: 100%;
    margin-bottom: 1;
}

.msg-label {
    height: 1;
    color: #101820;
    padding: 0 1;
}

.msg-body {
    height: auto;
    padding: 1 3;
}

/* HAL — blood-red eye accent */
MessageBubble.hal .msg-label {
    color: #2E0C10;
}

MessageBubble.hal .msg-body {
    background: #060810;
    color: #7090B0;
    border-left: solid #7A0000;
    margin-right: 14;
    padding-left: 3;
}

/* User — deep steel-blue accent */
MessageBubble.user .msg-label {
    text-align: right;
    color: #0E1A2C;
}

MessageBubble.user .msg-body {
    background: #05081A;
    color: #80A0BE;
    border-left: solid #0F2860;
    margin-left: 14;
    padding-left: 3;
}

/* ─── Bottom panel (status + input, pinned to bottom) ── */
#bottom-panel {
    dock: bottom;
    height: 4;
}

StatusBar {
    height: 1;
    background: #05060D;
    color: #14202C;
    padding: 0 3;
}

#input-row {
    height: 3;
    background: #040710;
    padding: 0 2;
}

#input-prefix {
    width: 3;
    height: 1fr;
    content-align: left middle;
    color: #7A0000;
    text-style: bold;
}

#user-input {
    width: 1fr;
    height: 1fr;
    background: #03060C;
    color: #7090B0;
    border: tall #0C1828;
    padding: 0 1;
}

#user-input:focus {
    border: tall #520000;
    color: #90B0CC;
    background: #050810;
}
"""


# ─── Widgets ──────────────────────────────────────────────────────────────────

class HalHeader(Static):
    """Top header: HAL branding + spinning eye + session ID + clock."""

    def __init__(self, session_id: str) -> None:
        super().__init__("")
        self._session = session_id[:8].upper()
        self._thinking = False
        self._frame = 0
        self._mem = 0

    def on_mount(self) -> None:
        self._draw()

    def _draw(self) -> None:
        if self._thinking:
            eye = _SPIN[self._frame % len(_SPIN)]
            eye_color = "#EE1030"
            state = "PROCESSING"
        else:
            eye = "●"
            eye_color = "#7A0000"
            state = "READY"

        ts = datetime.now().strftime("%H:%M:%S")
        sep = "[dim #121820]──[/dim #121820]"

        self.update(
            f"[bold {eye_color}]{eye}  H · A · L[/bold {eye_color}]"
            f"  {sep}"
            f"  [dim #182430]{self._session}[/dim #182430]"
            f"  {sep}"
            f"  [{eye_color}]{state}[/{eye_color}]"
            f"  {sep}"
            f"  [dim #182430]{self._mem} mem[/dim #182430]"
            f"  {sep}"
            f"  [dim #1A2A3A]{ts}[/dim #1A2A3A]"
        )

    def tick(self) -> None:
        if self._thinking:
            self._frame += 1
        self._draw()

    def set_thinking(self, val: bool) -> None:
        self._thinking = val
        self._draw()

    def set_mem(self, count: int) -> None:
        self._mem = count
        self._draw()


class MessageBubble(Widget):
    """Single chat transmission — with timestamp meta-header."""

    def __init__(self, author: str, text: str = "", is_hal: bool = False) -> None:
        super().__init__(classes="hal" if is_hal else "user")
        self._author = author
        self._text = text
        self._is_hal = is_hal
        self._ts = datetime.now().strftime("%H:%M:%S")

    def compose(self) -> ComposeResult:
        dashes = "─" * 28
        if self._is_hal:
            lbl = (
                f"[bold #7A0000]◈ HAL[/bold #7A0000]"
                f"  [dim #121820]{dashes}  {self._ts}[/dim #121820]"
            )
        else:
            lbl = (
                f"[dim #0E1A2C]{self._ts}  {dashes}[/dim #0E1A2C]"
                f"  [bold #183060]YOU ◈[/bold #183060]"
            )
        yield Label(lbl, classes="msg-label")
        yield Static(self._text or "", classes="msg-body", markup=False)

    def update_text(self, text: str) -> None:
        try:
            self.query_one(".msg-body", Static).update(text)
        except NoMatches:
            pass


class StatusBar(Static):
    """Minimal keybind hint bar."""

    def __init__(self) -> None:
        super().__init__("")
        self._thinking = False

    def on_mount(self) -> None:
        self._draw()

    def _draw(self) -> None:
        if self._thinking:
            eye = "[bold #CC1020]◈[/bold #CC1020]"
        else:
            eye = "[dim #141E28]◈[/dim #141E28]"
        self.update(
            f"{eye}  "
            "[dim #14202A]ctrl+c · quit    ctrl+l · clear    enter · send[/dim #14202A]"
        )

    def set_thinking(self, val: bool) -> None:
        self._thinking = val
        self._draw()


# ─── Main App ─────────────────────────────────────────────────────────────────

class HalApp(App):
    """HAL personal AI terminal."""

    CSS = CSS

    BINDINGS = [
        Binding("ctrl+c", "quit", "Quit"),
        Binding("escape", "quit", "Quit"),
        Binding("ctrl+l", "clear_chat", "Clear"),
    ]

    def __init__(self, agent: "Agent", memory: "Memory") -> None:
        super().__init__()
        self._agent = agent
        self._memory = memory
        self._session_id = str(uuid.uuid4())
        self._thinking_bubble: Optional[MessageBubble] = None
        self._spin_frame = 0

    def compose(self) -> ComposeResult:
        yield HalHeader(session_id=self._session_id)
        with ScrollableContainer(id="chat-container"):
            yield Static(
                "[dim #0F1820]─────────────  SESSION INITIALIZED  ─────────────[/dim #0F1820]",
                classes="session-marker",
            )
        with Vertical(id="bottom-panel"):
            yield StatusBar()
            with Horizontal(id="input-row"):
                yield Static("›", id="input-prefix")
                yield Input(placeholder="  transmission...", id="user-input")

    async def on_mount(self) -> None:
        self.query_one("#user-input", Input).focus()
        await self._refresh_mem()
        self.set_interval(0.1, self._tick)

    def _tick(self) -> None:
        try:
            self.query_one(HalHeader).tick()
        except NoMatches:
            pass
        if self._thinking_bubble is not None:
            self._spin_frame += 1
            self._thinking_bubble.update_text(
                f"{_SPIN[self._spin_frame % len(_SPIN)]}  processing..."
            )

    async def _refresh_mem(self) -> None:
        count = await self._memory.count()
        try:
            self.query_one(HalHeader).set_mem(count)
        except NoMatches:
            pass

    def action_clear_chat(self) -> None:
        c = self.query_one("#chat-container", ScrollableContainer)
        for child in list(c.children):
            child.remove()

    async def on_input_submitted(self, event: Input.Submitted) -> None:
        text = event.value.strip()
        if not text:
            return

        self.query_one("#user-input", Input).value = ""
        c = self.query_one("#chat-container", ScrollableContainer)

        await c.mount(MessageBubble("You", text, is_hal=False))

        hal_bubble = MessageBubble("Hal", "", is_hal=True)
        self._thinking_bubble = hal_bubble
        self._spin_frame = 0
        await c.mount(hal_bubble)
        c.scroll_end(animate=False)

        try:
            self.query_one(HalHeader).set_thinking(True)
            self.query_one(StatusBar).set_thinking(True)
        except NoMatches:
            pass

        from core.bus import Message

        chunks: list[str] = []
        first_chunk = True

        def on_chunk(chunk: str) -> None:
            nonlocal first_chunk
            if first_chunk:
                first_chunk = False
                self._thinking_bubble = None  # kill spin animation
            chunks.append(chunk)
            hal_bubble.update_text("".join(chunks))
            c.scroll_end(animate=False)

        async def _run() -> None:
            await self._agent.handle_streaming(
                message=Message(
                    text=text,
                    channel="tui",
                    user_id="shane",
                    session_id=self._session_id,
                ),
                stream_callback=on_chunk,
            )
            self._thinking_bubble = None
            try:
                self.query_one(HalHeader).set_thinking(False)
                self.query_one(StatusBar).set_thinking(False)
            except NoMatches:
                pass
            await self._refresh_mem()
            c.scroll_end(animate=False)

        asyncio.create_task(_run())
