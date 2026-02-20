"""Google Gemini provider adapter."""

from __future__ import annotations

import os

from google import genai

from .base import Provider

DEFAULT_MODEL = "gemini-2.0-flash"


class GeminiProvider(Provider):
    name = "gemini"

    def __init__(self) -> None:
        api_key = os.environ.get("GOOGLE_API_KEY")
        if not api_key:
            raise EnvironmentError("GOOGLE_API_KEY is not set. Add it to your .env file.")
        self._client = genai.Client(api_key=api_key)

    def generate(self, system: str, user: str, *, model: str | None = None, temperature: float = 0.7) -> str:
        resp = self._client.models.generate_content(
            model=model or DEFAULT_MODEL,
            contents=f"{system}\n\n{user}",
            config=genai.types.GenerateContentConfig(temperature=temperature),
        )
        return resp.text or ""
