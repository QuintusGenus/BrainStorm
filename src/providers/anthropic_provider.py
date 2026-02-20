"""Anthropic provider adapter."""

from __future__ import annotations

import os

import anthropic

from .base import Provider

DEFAULT_MODEL = "claude-sonnet-4-5-20250929"


class AnthropicProvider(Provider):
    name = "anthropic"

    def __init__(self) -> None:
        api_key = os.environ.get("ANTHROPIC_API_KEY")
        if not api_key:
            raise EnvironmentError("ANTHROPIC_API_KEY is not set. Add it to your .env file.")
        self._client = anthropic.Anthropic(api_key=api_key)

    def generate(self, system: str, user: str, *, model: str | None = None, temperature: float = 0.7) -> str:
        resp = self._client.messages.create(
            model=model or DEFAULT_MODEL,
            max_tokens=4096,
            temperature=temperature,
            system=system,
            messages=[{"role": "user", "content": user}],
        )
        return resp.content[0].text
