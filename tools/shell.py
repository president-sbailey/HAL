"""Shell tool — execute bash commands."""

from __future__ import annotations

import asyncio

from tools.registry import Tool, ToolRegistry


async def shell_run(command: str, timeout: int = 30) -> str:
    """Run a shell command and return stdout + stderr."""
    try:
        proc = await asyncio.create_subprocess_shell(
            command,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await asyncio.wait_for(
            proc.communicate(), timeout=timeout
        )
        out = stdout.decode(errors="replace")
        err = stderr.decode(errors="replace")
        rc = proc.returncode
        parts = []
        if out:
            parts.append(out)
        if err:
            parts.append(f"[stderr]\n{err}")
        parts.append(f"[exit: {rc}]")
        return "\n".join(parts)
    except asyncio.TimeoutError:
        return f"[error] Command timed out after {timeout}s: {command}"
    except Exception as exc:
        return f"[error] {exc}"


def register_shell(registry: ToolRegistry, timeout: int = 30) -> None:
    async def _run(command: str) -> str:
        return await shell_run(command, timeout=timeout)

    registry.register(Tool(
        name="shell",
        description=(
            "Execute a bash shell command on Shane's Mac and return the output. "
            "Use for file operations, running scripts, system queries, etc."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "command": {
                    "type": "string",
                    "description": "The bash command to execute.",
                },
            },
            "required": ["command"],
        },
        fn=_run,
    ))
