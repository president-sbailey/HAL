# Hal

A local-only personal AI assistant with semantic memory, running entirely on your Mac. No cloud APIs required.

## Overview

Hal is a personal AI assistant that runs locally using the Gemini CLI for AI and a local embedding model for semantic memory. The key feature is **semantic memory** — you can ask "what did Dylan say about that realty lead?" and Hal finds "CoVA Collective Realty were not real leads" even though none of those words match. It searches by *meaning*, not keywords.

## Features

- **Semantic memory** — LanceDB vector store with local `all-MiniLM-L6-v2` embeddings (no API keys, fully offline)
- **Gemini CLI backend** — uses your locally authenticated `gemini` CLI, no API key needed
- **Terminal TUI** — clean Textual chat interface
- **Tools** — shell commands, browser (Playwright), file read/write, clipboard
- **5-search protocol** — automatically retrieves relevant memories before every response
- **`memdb` CLI** — standalone tool to store/search/manage memories without running Hal

## Architecture

```
Terminal TUI ──→  asyncio Queue  ──→  Agent (Gemini CLI)  ──→  Tool Runner
                                            ↓                  ↙   ↓   ↘
                                    5-Search Protocol     Shell Browser Files
                                            ↓
                                    MEMORY CONTEXT injected
                                            ↓
                              LanceDB (~/.hal/memory/)
                              (all-MiniLM-L6-v2, 384 dims, local)
```

## Requirements

- macOS (Apple Silicon recommended)
- Python 3.12+
- [Gemini CLI](https://github.com/google-gemini/gemini-cli) installed and authenticated (`gemini -p "hello"` should work)

## Installation

```bash
git clone https://github.com/president-sbailey/HAL.git
cd HAL

python3 -m venv .venv
source .venv/bin/activate

pip install -r requirements.txt

# Install Playwright browsers (for browser tool)
playwright install chromium
```

## Usage

### Start Hal TUI

```bash
source .venv/bin/activate
python main.py
```

### Standalone memory CLI

```bash
# Store a memory
memdb store "Dylan warned not to contact CoVA Collective Realty — not a real lead" \
  --type blocklist --source dylan --importance 9

# Semantic search (finds by meaning, not keywords)
memdb search "what did dylan say about realty"

# View recent memories
memdb list --limit 20

# Stats
memdb stats

# Delete by UUID
memdb delete <uuid>
```

## Project Structure

```
Hal/
├── main.py              # Entry point — starts the TUI
├── memdb.py             # Standalone memdb CLI (typer + rich)
├── config.yaml          # All configuration
├── requirements.txt
├── core/
│   ├── agent.py         # Gemini CLI loop + tool dispatch + 5-search protocol
│   ├── memory.py        # LanceDB backend (async wrapper)
│   ├── bus.py           # asyncio message queue
│   └── config.py        # Pydantic config models
├── channels/
│   ├── tui.py           # Textual TUI chat app
│   ├── telegram.py      # Telegram bot (Phase 2)
│   └── imessage.py      # iMessage via AppleScript (Phase 2)
├── tools/
│   ├── registry.py      # Tool registry + schema generation
│   ├── shell.py         # Bash execution
│   ├── browser.py       # Playwright browser control
│   ├── files.py         # File read/write/search
│   ├── clipboard.py     # macOS pbcopy/pbpaste
│   └── memdb_tool.py    # memdb_store tool (Hal-facing)
└── skills/              # Drop .py files here — auto-loaded at startup
```

## Memory System

Memories are stored in `~/.hal/memory/` (LanceDB format). Each memory has:

- **content** — deep-encoded: WHO/WHAT/WHEN/WHY/NEXT
- **type** — `fact | instruction | decision | commitment | conversation | blocklist`
- **importance** — 1–10 scale
- **source** — who provided it (shane, hal, system, etc.)

The 5-search protocol runs automatically before every response:
1. General topic search
2. Blocklist check
3. Standing instructions
4. Prior decisions
5. Conversation history with the person

## Configuration

Edit `config.yaml` to adjust:

- `claude.model` — Gemini model to use
- `memory.db_path` — where memories are stored (default: `~/.hal/memory`)
- `memory.context_window` — how many conversation turns to include
- `tools.*` — enable/disable individual tools
- `channels.*` — enable Telegram, iMessage, or terminal

## Privacy

- All AI processing goes through the locally installed Gemini CLI using your Google account auth
- Embeddings are computed locally with `all-MiniLM-L6-v2` — no data leaves your machine for embeddings
- Memories are stored locally at `~/.hal/memory/`
- No telemetry, no cloud storage

## License

MIT
