"""memdb — standalone CLI for Hal's semantic memory store.

Usage:
    memdb store "content" [--type TYPE] [--source SOURCE] [--tags TAGS] [--importance N]
    memdb search "query" [--type TYPE] [--limit N]
    memdb list [--limit N]
    memdb stats
    memdb delete <uuid>
    memdb consolidate
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table
from rich.text import Text

# Ensure project root on path
sys.path.insert(0, str(Path(__file__).parent))

from core.config import load_config
from core.memory import Memory

app = typer.Typer(
    name="memdb",
    help="Hal semantic memory CLI — store and search memories.",
    no_args_is_help=True,
)
console = Console()


def _run(coro) -> None:
    """Run a coroutine with a connected Memory instance."""
    config = load_config()
    memory = Memory(
        db_path=config.memory.resolved_db_path(),
        model_name=config.embedding.model,
    )

    async def _inner():
        await memory.connect()
        return await coro(memory)

    return asyncio.run(_inner())


# ─── Commands ────────────────────────────────────────────────────────────────

@app.command()
def store(
    content: str = typer.Argument(..., help="Memory content to store."),
    type: str = typer.Option("fact", "--type", "-t",
                             help="fact | instruction | decision | commitment | conversation | blocklist"),
    source: str = typer.Option("shane", "--source", "-s",
                               help="Who provided this: shane | dylan | hal | system | email"),
    tags: str = typer.Option("", "--tags", help="Comma-separated tags."),
    importance: int = typer.Option(5, "--importance", "-i",
                                   help="Importance 1-10 (1-3 routine, 4-6 useful, 7-8 important, 9-10 CRITICAL)"),
    expires_at: Optional[str] = typer.Option(None, "--expires",
                                             help="ISO 8601 expiry date, e.g. 2026-12-31"),
) -> None:
    """Store a new memory."""
    async def _do(memory: Memory) -> None:
        record_id = await memory.store(
            content=content,
            type=type,
            source=source,
            tags=tags,
            importance=importance,
            expires_at=expires_at,
        )
        console.print(f"[green]Stored[/green] [{type}] importance:{importance}")
        console.print(f"  UUID: [cyan]{record_id}[/cyan]")
        console.print(f"  Content: {content[:120]}")

    _run(_do)


@app.command()
def search(
    query: str = typer.Argument(..., help="Natural language search query."),
    type: Optional[str] = typer.Option(None, "--type", "-t",
                                       help="Filter by type: fact | instruction | decision | commitment | conversation | blocklist"),
    limit: int = typer.Option(10, "--limit", "-n", help="Max results."),
) -> None:
    """Search memories using semantic similarity."""
    async def _do(memory: Memory) -> None:
        console.print(f"[dim]Searching:[/dim] {query!r}"
                      + (f" [type={type}]" if type else ""))
        results = await memory.search(query, type=type, limit=limit)
        if not results:
            console.print("[yellow]No memories found.[/yellow]")
            return

        table = Table(
            show_header=True, header_style="bold cyan",
            box=None, expand=True,
        )
        table.add_column("#", width=3)
        table.add_column("Type", width=12)
        table.add_column("Src", width=8)
        table.add_column("Imp", width=4)
        table.add_column("Score", width=7)
        table.add_column("Content")

        for i, r in enumerate(results, 1):
            score = r.get("_distance", r.get("score", ""))
            score_str = f"{score:.3f}" if isinstance(score, float) else str(score)
            content = r["content"]
            if len(content) > 100:
                content = content[:97] + "..."
            table.add_row(
                str(i),
                r.get("type", ""),
                r.get("source", ""),
                str(r.get("importance", "")),
                score_str,
                content,
            )

        console.print(table)
        console.print(f"[dim]{len(results)} result(s)[/dim]")

    _run(_do)


@app.command(name="list")
def list_memories(
    limit: int = typer.Option(20, "--limit", "-n", help="Number of recent memories."),
) -> None:
    """List recent memories."""
    async def _do(memory: Memory) -> None:
        items = await memory.list_recent(limit=limit)
        if not items:
            console.print("[yellow]No memories stored yet.[/yellow]")
            return

        table = Table(
            show_header=True, header_style="bold cyan",
            box=None, expand=True,
        )
        table.add_column("Type", width=12)
        table.add_column("Source", width=8)
        table.add_column("Imp", width=4)
        table.add_column("Created", width=22)
        table.add_column("Content")

        for r in items:
            content = r.get("content", "")
            if len(content) > 80:
                content = content[:77] + "..."
            table.add_row(
                r.get("type", ""),
                r.get("source", ""),
                str(r.get("importance", "")),
                r.get("created_at", "")[:19],
                content,
            )

        console.print(table)

    _run(_do)


@app.command()
def stats() -> None:
    """Show memory statistics."""
    async def _do(memory: Memory) -> None:
        s = await memory.stats()
        console.print("[bold cyan]Memory Stats[/bold cyan]")
        console.print(f"  Total:   [green]{s['total']}[/green]")
        console.print(f"  Oldest:  {s.get('oldest', 'N/A')}")
        console.print(f"  Newest:  {s.get('newest', 'N/A')}")
        console.print()
        console.print("[bold]By type:[/bold]")
        for t, count in sorted(s.get("by_type", {}).items()):
            console.print(f"  {t:<15} {count}")

    _run(_do)


@app.command()
def delete(
    memory_id: str = typer.Argument(..., help="UUID of memory to delete."),
) -> None:
    """Delete a memory by UUID."""
    async def _do(memory: Memory) -> None:
        ok = await memory.delete(memory_id)
        if ok:
            console.print(f"[green]Deleted[/green] {memory_id}")
        else:
            console.print(f"[red]Not found:[/red] {memory_id}")

    _run(_do)


@app.command()
def consolidate() -> None:
    """Analyze memories and suggest merges/pruning (uses Gemini CLI)."""
    import json
    import re
    import subprocess

    async def _do(memory: Memory) -> None:
        all_mems = await memory.consolidate()
        if not all_mems:
            console.print("[yellow]No memories to consolidate.[/yellow]")
            return

        console.print(f"[dim]Analyzing {len(all_mems)} memories via Gemini...[/dim]")

        summary = [
            {"id": m["id"], "type": m["type"], "importance": m["importance"],
             "retrieval_count": m["retrieval_count"], "last_accessed": m["last_accessed"],
             "created_at": m["created_at"], "content": m["content"][:200]}
            for m in all_mems
        ]

        prompt = (
            "You are analyzing a semantic memory store. Review these memories and suggest:\n"
            "1. Duplicates to merge (list IDs + merged content)\n"
            "2. Low-value entries to prune (importance < 3 AND last_accessed > 30 days ago)\n"
            "3. Entries whose importance should be raised (high retrieval_count)\n\n"
            "Format your response as:\n"
            "MERGE: [id1, id2] -> 'merged content'\n"
            "PRUNE: [id1, id2, ...]\n"
            "PROMOTE: [id1: 5->8, ...]\n\n"
            "Memories:\n" + json.dumps(summary, indent=2)
        )

        result = subprocess.run(
            ["gemini", "-p", prompt, "--output-format", "text"],
            capture_output=True, text=True,
        )
        suggestion = result.stdout.strip()
        if not suggestion:
            console.print("[red]Gemini returned no response.[/red]")
            return

        console.print("\n[bold cyan]Consolidation Suggestions:[/bold cyan]")
        console.print(suggestion)
        console.print()

        apply = typer.confirm("Apply these changes?", default=False)
        if not apply:
            console.print("[dim]No changes made.[/dim]")
            return

        for line in suggestion.split("\n"):
            line = line.strip()
            if line.startswith("PRUNE:"):
                ids = re.findall(r'[0-9a-f]{8}-[0-9a-f-]{27}', line)
                for mid in ids:
                    await memory.delete(mid)
                    console.print(f"[red]Pruned:[/red] {mid}")

        console.print("[green]Consolidation complete.[/green]")

    _run(_do)


if __name__ == "__main__":
    app()
