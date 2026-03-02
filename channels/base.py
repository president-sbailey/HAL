"""Abstract base class for Hal channels."""

from __future__ import annotations

from abc import ABC, abstractmethod

from core.bus import MessageBus


class Channel(ABC):
    """A channel receives user messages and sends Hal responses."""

    def __init__(self, bus: MessageBus) -> None:
        self._bus = bus

    @abstractmethod
    async def start(self) -> None:
        """Start the channel (listen for incoming messages)."""

    @abstractmethod
    async def stop(self) -> None:
        """Gracefully stop the channel."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Channel identifier string."""
