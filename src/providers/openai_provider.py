"""OpenAI provider adapter."""

from __future__ import annotations

import os

from openai import OpenAI

from .base import Provider

DEFAULT_MODEL = "gpt-4.1-mini"


class OpenAIProvider(Provider):
    name = "openai"

    def __init__(self) -> None:
        api_key = os.environ.get("OPENAI_API_KEY")
        if not api_key:
            raise EnvironmentError("OPENAI_API_KEY is not set. Add it to your .env file.")
        self._client = OpenAI(api_key=api_key)

    def generate(self, system: str, user: str, *, model: str | None = None, temperature: float = 0.7) -> str:
        resp = self._client.chat.completions.create(
            model=model or DEFAULT_MODEL,
            temperature=temperature,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        )
        return resp.choices[0].message.content or ""
