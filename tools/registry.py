"""Tool registry — registers tools and generates Claude API schemas."""

from __future__ import annotations

from typing import Any, Callable, Coroutine


class Tool:
    """Descriptor for a single callable tool."""

    def __init__(
        self,
        name: str,
        description: str,
        input_schema: dict,
        fn: Callable[..., Coroutine[Any, Any, Any]],
    ) -> None:
        self.name = name
        self.description = description
        self.input_schema = input_schema
        self.fn = fn

    def claude_schema(self) -> dict:
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": self.input_schema,
        }


class ToolRegistry:
    """Central registry for all Hal tools."""

    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        self._tools[tool.name] = tool

    def claude_schemas(self) -> list[dict]:
        return [t.claude_schema() for t in self._tools.values()]

    async def call(self, name: str, input_data: dict) -> Any:
        if name not in self._tools:
            raise ValueError(f"Unknown tool: {name!r}")
        return await self._tools[name].fn(**input_data)

    def tool_names(self) -> list[str]:
        return list(self._tools.keys())
