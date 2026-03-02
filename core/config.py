"""Pydantic configuration models for Hal."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import yaml
from pydantic import BaseModel, Field


class ClaudeConfig(BaseModel):
    model: str = "claude-opus-4-6"
    max_tokens: int = 8192
    system_prompt: str = "You are Hal, a personal AI assistant."


class EmbeddingConfig(BaseModel):
    model: str = "all-MiniLM-L6-v2"  # local sentence-transformers model, no API key needed


class MemoryConfig(BaseModel):
    db_path: str = "~/.hal/memory"
    context_window: int = 20

    def resolved_db_path(self) -> Path:
        return Path(self.db_path).expanduser()


class TelegramConfig(BaseModel):
    enabled: bool = False
    bot_token: str = ""
    allowed_users: list[int] = Field(default_factory=list)

    def resolved_bot_token(self) -> str:
        return self.bot_token or os.environ.get("TELEGRAM_BOT_TOKEN", "")


class IMessageConfig(BaseModel):
    enabled: bool = False
    allowed_contacts: list[str] = Field(default_factory=list)
    poll_interval: int = 5


class TerminalConfig(BaseModel):
    enabled: bool = True


class ChannelsConfig(BaseModel):
    telegram: TelegramConfig = Field(default_factory=TelegramConfig)
    imessage: IMessageConfig = Field(default_factory=IMessageConfig)
    terminal: TerminalConfig = Field(default_factory=TerminalConfig)


class ShellToolConfig(BaseModel):
    enabled: bool = True
    timeout: int = 30


class BrowserToolConfig(BaseModel):
    enabled: bool = True
    headless: bool = True


class FilesToolConfig(BaseModel):
    enabled: bool = True
    allowed_paths: list[str] = Field(default_factory=list)


class ClipboardToolConfig(BaseModel):
    enabled: bool = True


class ToolsConfig(BaseModel):
    shell: ShellToolConfig = Field(default_factory=ShellToolConfig)
    browser: BrowserToolConfig = Field(default_factory=BrowserToolConfig)
    files: FilesToolConfig = Field(default_factory=FilesToolConfig)
    clipboard: ClipboardToolConfig = Field(default_factory=ClipboardToolConfig)


class SchedulerConfig(BaseModel):
    reminders_path: str = "~/.hal/reminders.json"


class HalConfig(BaseModel):
    claude: ClaudeConfig = Field(default_factory=ClaudeConfig)
    embedding: EmbeddingConfig = Field(default_factory=EmbeddingConfig)
    memory: MemoryConfig = Field(default_factory=MemoryConfig)
    channels: ChannelsConfig = Field(default_factory=ChannelsConfig)
    tools: ToolsConfig = Field(default_factory=ToolsConfig)
    scheduler: SchedulerConfig = Field(default_factory=SchedulerConfig)


def load_config(path: str | Path | None = None) -> HalConfig:
    """Load configuration from YAML file, falling back to defaults."""
    if path is None:
        # Look for config.yaml next to main.py
        path = Path(__file__).parent.parent / "config.yaml"

    path = Path(path)
    if not path.exists():
        return HalConfig()

    with open(path) as f:
        data = yaml.safe_load(f) or {}

    return HalConfig(**data)
