"""Abstract base class for LLM provider adapters."""

from __future__ import annotations

from abc import ABC, abstractmethod


class Provider(ABC):
    """Minimal interface every provider adapter must implement."""

    name: str

    @abstractmethod
    def generate(self, system: str, user: str, *, model: str | None = None, temperature: float = 0.7) -> str:
        """Send a system + user prompt pair and return the raw text response."""
        ...
