"""Hal entry point."""

from __future__ import annotations

import asyncio
import logging
import sys
from pathlib import Path

# Ensure the project root is on sys.path when run as a script
sys.path.insert(0, str(Path(__file__).parent))

from core.config import load_config
from core.memory import Memory
from tools.registry import ToolRegistry
from tools.shell import register_shell
from tools.browser import register_browser
from tools.files import register_files
from tools.clipboard import register_clipboard
from tools.memdb_tool import register_memdb

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
)
logger = logging.getLogger("hal")


async def _run_tui(config, memory: Memory, registry: ToolRegistry) -> None:
    from core.agent import Agent
    from core.bus import MessageBus
    from channels.tui import HalApp

    bus = MessageBus()
    agent = Agent(config=config, memory=memory, tool_registry=registry, bus=bus)

    app = HalApp(agent=agent, memory=memory)
    await app.run_async()


def _build_registry(config, memory: Memory) -> ToolRegistry:
    registry = ToolRegistry()

    if config.tools.shell.enabled:
        register_shell(registry, timeout=config.tools.shell.timeout)

    if config.tools.browser.enabled:
        register_browser(registry, headless=config.tools.browser.headless)

    if config.tools.files.enabled:
        register_files(registry, allowed_paths=config.tools.files.allowed_paths or None)

    if config.tools.clipboard.enabled:
        register_clipboard(registry)

    # Memory tools always registered
    register_memdb(registry, memory)

    # Scheduler tools (require shell to be enabled for crontab operations)
    if config.tools.shell.enabled:
        from tools.scheduler import register_scheduler_tools
        register_scheduler_tools(registry)

    return registry


def main() -> None:
    config = load_config()

    memory = Memory(
        db_path=config.memory.resolved_db_path(),
        model_name=config.embedding.model,
    )

    async def _startup() -> None:
        logger.info("Connecting to LanceDB at %s", config.memory.resolved_db_path())
        await memory.connect()
        stats = await memory.stats()
        logger.info("Memory ready: %d total memories", stats["total"])

        registry = _build_registry(config, memory)
        logger.info("Tools registered: %s", registry.tool_names())

        if config.channels.terminal.enabled:
            await _run_tui(config, memory, registry)

    asyncio.run(_startup())


if __name__ == "__main__":
    main()
