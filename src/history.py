"""Lightweight session history stored as a local JSON file."""

from __future__ import annotations

import json
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
HISTORY_FILE = DATA_DIR / "history.json"


class HistoryStore:
    """Read/write a flat list of session summaries to data/history.json."""

    def __init__(self) -> None:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        self._path = HISTORY_FILE

    def list_sessions(self) -> list[dict]:
        """Return sessions newest-first."""
        if not self._path.exists():
            return []
        try:
            data = json.loads(self._path.read_text())
        except (json.JSONDecodeError, OSError):
            return []
        return list(reversed(data))

    def add_session(self, entry: dict) -> None:
        """Append a session summary and persist."""
        sessions: list[dict] = []
        if self._path.exists():
            try:
                sessions = json.loads(self._path.read_text())
            except (json.JSONDecodeError, OSError):
                sessions = []
        sessions.append(entry)
        self._path.write_text(json.dumps(sessions, indent=2))
