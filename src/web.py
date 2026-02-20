"""FastAPI web backend for BrainStorm — browser-based UI.

Run with:  python -m src.web
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime
from pathlib import Path
from threading import Thread

from dotenv import load_dotenv
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

from .history import HistoryStore
from .orchestrator import run_pipeline
from .providers.base import Provider
from .providers.fake_provider import FakeProvider

load_dotenv()

LOGS_DIR = Path(__file__).resolve().parent.parent / "logs"
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"

logger = logging.getLogger(__name__)

app = FastAPI(title="BrainStorm")
history_store = HistoryStore()


# ── Static files ─────────────────────────────────────────────────

@app.get("/", response_class=HTMLResponse)
async def index():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/history")
async def get_history():
    return JSONResponse(history_store.list_sessions())


@app.get("/api/logs/{filename}")
async def get_log(filename: str):
    # Path traversal protection
    if ".." in filename or "/" in filename or "\\" in filename:
        return JSONResponse({"error": "invalid filename"}, status_code=400)
    path = LOGS_DIR / filename
    if not path.exists():
        return JSONResponse({"error": "not found"}, status_code=404)
    return JSONResponse(json.loads(path.read_text()))


# ── WebSocket pipeline streaming ─────────────────────────────────

@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    await ws.accept()
    try:
        while True:
            data = await ws.receive_json()
            action = data.get("action")

            if action == "evaluate":
                await _run_evaluation(ws, data)
            else:
                await ws.send_json({"type": "error", "message": f"Unknown action: {action}"})
    except WebSocketDisconnect:
        pass


async def _run_evaluation(ws: WebSocket, data: dict):
    idea = data.get("idea", "").strip()
    if not idea:
        await ws.send_json({"type": "error", "message": "No idea provided"})
        return

    rounds = int(data.get("rounds", 2))
    judge_mode = data.get("judge_mode", "ensemble")
    dry_run = data.get("dry_run", True)
    provider_names = data.get("providers", ["openai", "anthropic", "gemini"])
    model_overrides: dict[str, str] = data.get("models", {})
    judge_provider_name: str | None = data.get("judge_provider")

    queue: asyncio.Queue = asyncio.Queue()
    loop = asyncio.get_event_loop()

    def on_event(event: dict):
        """Bridge sync pipeline thread → async queue."""
        loop.call_soon_threadsafe(queue.put_nowait, event)

    # Build providers
    providers: dict[str, Provider] = {}
    models: dict[str, str | None] = {}

    if dry_run:
        for name in provider_names:
            p = FakeProvider()
            p.name = name
            providers[name] = p
            models[name] = model_overrides.get(name)
    else:
        from .run import PROVIDER_REGISTRY, _register_providers
        _register_providers()
        for name in provider_names:
            cls = PROVIDER_REGISTRY.get(name)
            if cls is None:
                await ws.send_json({"type": "error", "message": f"Unknown provider: {name}"})
                return
            try:
                providers[name] = cls()
            except EnvironmentError as exc:
                await ws.send_json({"type": "error", "message": str(exc)})
                return
            models[name] = model_overrides.get(name)

    # Run pipeline in thread, stream events via queue
    result_holder: dict = {}

    def _run():
        try:
            run_log = run_pipeline(
                idea=idea,
                rounds=rounds,
                providers=providers,
                models=models,
                judge_provider_name=judge_provider_name,
                judge_mode=judge_mode,
                on_event=on_event,
            )
            result_holder["run_log"] = run_log
        except RuntimeError as exc:
            result_holder["error"] = str(exc)
        finally:
            loop.call_soon_threadsafe(queue.put_nowait, None)  # sentinel

    thread = Thread(target=_run, daemon=True)
    thread.start()

    # Stream events to browser
    while True:
        event = await queue.get()
        if event is None:
            break
        # Make event JSON-serializable (Decision model → dict)
        serializable = _make_serializable(event)
        await ws.send_json(serializable)

    thread.join(timeout=5)

    if "error" in result_holder:
        await ws.send_json({"type": "pipeline_error", "message": result_holder["error"]})
        return

    run_log = result_holder["run_log"]

    # Save log file
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_path = LOGS_DIR / f"run_{timestamp}.json"
    log_path.write_text(run_log.model_dump_json(indent=2))

    # Save to history
    winner = run_log.decision.winner_idea if run_log.decision else "N/A"
    history_store.add_session({
        "id": f"run_{timestamp}",
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "idea": idea,
        "winner": winner,
        "rounds": rounds,
        "providers": list(provider_names),
        "judge_mode": judge_mode,
        "log_file": str(log_path),
    })

    await ws.send_json({
        "type": "pipeline_complete",
        "log_file": f"run_{timestamp}.json",
        "winner": winner,
    })


def _make_serializable(event: dict) -> dict:
    """Convert Pydantic models inside event dicts to plain dicts."""
    out = {}
    for k, v in event.items():
        if hasattr(v, "model_dump"):
            out[k] = v.model_dump()
        elif isinstance(v, dict):
            out[k] = _make_serializable(v)
        elif isinstance(v, list):
            out[k] = [
                item.model_dump() if hasattr(item, "model_dump") else item
                for item in v
            ]
        else:
            out[k] = v
    return out


# ── Entrypoint ───────────────────────────────────────────────────

@app.get("/api/config")
async def get_config():
    import os
    return JSONResponse({
        "companion_url": os.environ.get("COMPANION_URL", ""),
    })


def main():
    import os
    import uvicorn
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s", datefmt="%H:%M:%S")
    port = int(os.environ.get("PORT", 8000))
    print(f"\n  BrainStorm Web UI → http://localhost:{port}\n")
    uvicorn.run(app, host="0.0.0.0", port=port, log_level="info")


if __name__ == "__main__":
    main()
