"""Terminal UI for BrainStorm — Multi-Agent Idea Lab.

Run with:  python -m src.tui
"""

from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.widgets import Footer, Header, Input, Label, ListItem, ListView, RichLog, Static

from .history import HistoryStore
from .orchestrator import run_pipeline
from .providers.base import Provider
from .providers.fake_provider import FakeProvider

load_dotenv()

LOGS_DIR = Path(__file__).resolve().parent.parent / "logs"
logger = logging.getLogger(__name__)


# ── History sidebar item ──────────────────────────────────────────

class HistoryEntry(ListItem):
    """A single clickable history row."""

    def __init__(self, entry: dict) -> None:
        self.entry = entry
        super().__init__()

    def compose(self) -> ComposeResult:
        idea = self.entry.get("idea", "Unknown")
        ts = self.entry.get("timestamp", "")
        winner = self.entry.get("winner", "")
        truncated = idea if len(idea) <= 28 else idea[:28] + ".."
        yield Label(f"{truncated}\n[dim]{ts}  [green]{winner[:24]}[/green][/dim]")


# ── Main application ──────────────────────────────────────────────

class BrainStormApp(App):
    """Interactive terminal UI for multi-agent idea evaluation."""

    TITLE = "BrainStorm"
    SUB_TITLE = "Multi-Agent Idea Lab"

    CSS = """
    Screen {
        background: #080808;
        color: #cccccc;
    }

    Header {
        background: #101010;
        color: #00cc66;
    }

    Footer {
        background: #101010;
        color: #777777;
    }

    #main {
        height: 1fr;
    }

    #sidebar {
        width: 34;
        background: #0c0c0c;
        border-right: solid #222222;
    }

    #sidebar-title {
        color: #00cc66;
        text-style: bold;
        padding: 1 1;
        background: #101010;
        text-align: center;
        width: 100%;
    }

    #history-list {
        background: #0c0c0c;
        scrollbar-background: #0c0c0c;
        scrollbar-color: #333333;
    }

    #history-list > ListItem {
        background: #0c0c0c;
        color: #888888;
        padding: 0 1;
        height: 3;
    }

    #history-list > ListItem:hover {
        background: #141414;
    }

    #history-list > ListItem.-highlight {
        background: #0f1f0f;
        color: #00ff88;
    }

    #content {
        background: #080808;
    }

    #agent-log {
        background: #080808;
        color: #bbbbbb;
        padding: 1 2;
        scrollbar-background: #0c0c0c;
        scrollbar-color: #333333;
    }

    #settings-bar {
        height: 1;
        background: #111111;
        color: #555555;
        padding: 0 2;
    }

    Input {
        background: #0e0e0e;
        color: #00ee77;
        border: solid #222222;
        padding: 0 1;
    }

    Input:focus {
        border: solid #00aa55;
    }
    """

    BINDINGS = [
        Binding("ctrl+c", "quit", "Quit", priority=True),
        Binding("ctrl+l", "clear_log", "Clear"),
        Binding("f2", "cycle_judge", "Judge Mode"),
        Binding("f3", "toggle_dry", "Dry Run"),
        Binding("f4", "cycle_rounds", "Rounds"),
    ]

    def __init__(self) -> None:
        super().__init__()
        self.history_store = HistoryStore()
        self._rounds = 2
        self._judge_mode = "ensemble"
        self._dry_run = True
        self._provider_names = ["openai", "anthropic", "gemini"]
        self._is_running = False

    # ── Layout ────────────────────────────────────────────────────

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with Horizontal(id="main"):
            with Vertical(id="sidebar"):
                yield Static("  HISTORY", id="sidebar-title")
                yield ListView(id="history-list")
            with Vertical(id="content"):
                yield RichLog(id="agent-log", markup=True, wrap=True, highlight=True)
        yield Static(self._settings_text(), id="settings-bar")
        yield Input(placeholder="> Enter your business idea and press Enter...", id="idea-input")
        yield Footer()

    def on_mount(self) -> None:
        self._refresh_history()
        log = self.query_one("#agent-log", RichLog)
        log.write("")
        log.write("[bold #00cc66]  ____            _       ____  _                       [/bold #00cc66]")
        log.write("[bold #00cc66] | __ ) _ __ __ _(_)_ __ / ___|| |_ ___  _ __ _ __ ___  [/bold #00cc66]")
        log.write("[bold #00cc66] |  _ \\| '__/ _` | | '_ \\\\___ \\| __/ _ \\| '__| '_ ` _ \\ [/bold #00cc66]")
        log.write("[bold #00cc66] | |_) | | | (_| | | | | |___) | || (_) | |  | | | | | |[/bold #00cc66]")
        log.write("[bold #00cc66] |____/|_|  \\__,_|_|_| |_|____/ \\__\\___/|_|  |_| |_| |_|[/bold #00cc66]")
        log.write("")
        log.write("[dim]  Multi-Agent Idea Lab  —  Terminal UI[/dim]")
        log.write("")
        log.write("  Type a business idea below and press [bold]Enter[/bold].")
        log.write("  [dim]F2[/dim] Judge mode   [dim]F3[/dim] Dry/Live   [dim]F4[/dim] Rounds   [dim]Ctrl+L[/dim] Clear")
        log.write("")

    # ── Settings bar ──────────────────────────────────────────────

    def _settings_text(self) -> str:
        mode_tag = "[bold #00cc66]DRY RUN[/bold #00cc66]" if self._dry_run else "[bold #ff4444]LIVE[/bold #ff4444]"
        return (
            f" Rounds: [bold]{self._rounds}[/bold]"
            f"  |  Judge: [bold]{self._judge_mode}[/bold]"
            f"  |  {mode_tag}"
            f"  |  Providers: {','.join(self._provider_names)}"
        )

    def _update_settings_bar(self) -> None:
        self.query_one("#settings-bar", Static).update(self._settings_text())

    # ── Actions (keybindings) ─────────────────────────────────────

    def action_clear_log(self) -> None:
        self.query_one("#agent-log", RichLog).clear()

    def action_cycle_judge(self) -> None:
        cycle = {"ensemble": "single", "single": "independent", "independent": "ensemble"}
        self._judge_mode = cycle[self._judge_mode]
        self._update_settings_bar()

    def action_toggle_dry(self) -> None:
        self._dry_run = not self._dry_run
        self._update_settings_bar()

    def action_cycle_rounds(self) -> None:
        self._rounds = (self._rounds % 5) + 1
        self._update_settings_bar()

    # ── History sidebar ───────────────────────────────────────────

    def _refresh_history(self) -> None:
        lv = self.query_one("#history-list", ListView)
        lv.clear()
        for entry in self.history_store.list_sessions():
            lv.append(HistoryEntry(entry))

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        if isinstance(event.item, HistoryEntry):
            self._show_historical_run(event.item.entry)

    def _show_historical_run(self, entry: dict) -> None:
        log = self.query_one("#agent-log", RichLog)
        log.clear()

        log_file = entry.get("log_file", "")
        if not log_file or not Path(log_file).exists():
            log.write("[red]Log file not found.[/red]")
            return

        data = json.loads(Path(log_file).read_text())

        log.write(f"[bold #00cc66]{'=' * 54}[/bold #00cc66]")
        log.write(f"[bold]  HISTORICAL RUN[/bold]")
        log.write(f"[bold #00cc66]{'=' * 54}[/bold #00cc66]")
        log.write(f"  [bold]Idea:[/bold]       {data.get('idea', 'N/A')}")
        log.write(f"  [bold]Rounds:[/bold]     {data.get('rounds', 'N/A')}")
        log.write(f"  [bold]Judge mode:[/bold] {data.get('judge_mode', 'N/A')}")
        log.write(f"  [bold]Providers:[/bold]  {', '.join(data.get('providers', []))}")
        log.write("")

        # Show agent calls grouped by round
        prev_round = 0
        for call in data.get("agent_calls", []):
            rnd = call.get("round", 0)
            if rnd != prev_round:
                log.write(f"[bold cyan]  -- Round {rnd} {'- ' * 22}[/bold cyan]")
                prev_round = rnd

            role = call.get("role", "?")
            prov = call.get("provider", "?")
            parsed = call.get("parsed")

            if parsed:
                s = parsed.get("score", {})
                log.write(f"  [green]>[/green] {role} [dim]({prov})[/dim]")
                log.write(f"    [italic]\"{parsed.get('one_liner', '')}\"[/italic]")
                self._write_score_line(log, s)
                notes = parsed.get("notes", "")
                if notes:
                    log.write(f"    [dim]{notes[:90]}{'...' if len(notes) > 90 else ''}[/dim]")
            else:
                log.write(f"  [yellow]>[/yellow] {role} [dim]({prov}) — no parsed data[/dim]")

        # Show judge votes if ensemble
        votes = data.get("judge_votes", [])
        if votes:
            log.write(f"\n[bold #cc66ff]  -- Judge [ensemble] {'- ' * 17}[/bold #cc66ff]")
            for v in votes:
                winner = v.get("decision", {}).get("winner_idea", "?")
                log.write(f"  [#cc66ff]>[/] {v.get('provider', '?')} voted -> [cyan]{winner}[/cyan]")

        # Final decision
        decision = data.get("aggregated_decision") or data.get("decision")
        if decision:
            log.write("")
            self._write_decision(log, decision)

    # ── Input handling ────────────────────────────────────────────

    def on_input_submitted(self, event: Input.Submitted) -> None:
        idea = event.value.strip()
        if not idea or self._is_running:
            return
        event.input.value = ""
        self._is_running = True
        self.execute_pipeline(idea)

    # ── Pipeline worker (runs in background thread) ───────────────

    @work(thread=True)
    def execute_pipeline(self, idea: str) -> None:
        log_w = self.query_one("#agent-log", RichLog)

        def write(msg: str) -> None:
            self.call_from_thread(log_w.write, msg)

        def on_event(event: dict) -> None:
            t = event["type"]

            if t == "independent_phase_start":
                phase = event["phase"]
                name = event["phase_name"]
                write(f"\n[bold #ff8800]  -- Phase {phase}: {name} {'- ' * 16}[/bold #ff8800]")

            elif t == "round_start":
                write(f"\n[bold cyan]  -- Round {event['round']} {'- ' * 22}[/bold cyan]")

            elif t == "agent_start":
                role = event["role"]
                prov = event["provider"]
                model = event.get("model", "default")
                write(f"\n  [dim]> {role} -> {prov} ({model})[/dim]")
                write(f"  [dim]  Thinking as {role}...[/dim]")

            elif t == "agent_done":
                ev = event.get("evaluation", {})
                s = ev.get("score", {})
                role = event["role"]
                prov = event["provider"]
                write(f"  [green]>[/green] {role} [dim]({prov})[/dim]")
                write(f"    [italic]\"{ev.get('one_liner', 'N/A')}\"[/italic]")
                self.call_from_thread(self._write_score_line, log_w, s)
                risks = ev.get("killer_risks", [])
                if risks:
                    write(f"    [dim]Risk: {risks[0].get('risk', '')}{'  (+{} more)'.format(len(risks) - 1) if len(risks) > 1 else ''}[/dim]")
                notes = ev.get("notes", "")
                if notes:
                    write(f"    [dim]{notes[:90]}{'...' if len(notes) > 90 else ''}[/dim]")

            elif t == "judge_phase_start":
                mode = event["mode"]
                write(f"\n[bold #cc66ff]  -- Judge [{mode}] {'- ' * 20}[/bold #cc66ff]")

            elif t == "judge_start":
                write(f"  [dim]> Judge -> {event['provider']}  Deliberating...[/dim]")

            elif t == "judge_done":
                d = event.get("decision", {})
                write(f"  [#cc66ff]>[/] {event['provider']} voted -> [cyan]{d.get('winner_idea', '?')}[/cyan]")

            elif t == "judge_aggregated":
                d = event.get("decision", {})
                write("")
                self.call_from_thread(self._write_decision, log_w, d)

        # ── Header ──
        write(f"\n[bold #00cc66]{'=' * 54}[/bold #00cc66]")
        write(f"[bold]  NEW EVALUATION[/bold]")
        write(f"[bold #00cc66]{'=' * 54}[/bold #00cc66]")
        write(f"  [bold]Idea:[/bold]   {idea}")
        dry_label = "DRY RUN" if self._dry_run else "LIVE"
        write(f"  [dim]Rounds: {self._rounds}  |  Judge: {self._judge_mode}  |  {dry_label}[/dim]")

        # ── Build providers ──
        providers: dict[str, Provider] = {}
        models: dict[str, str | None] = {}
        if self._dry_run:
            for name in self._provider_names:
                p = FakeProvider()
                p.name = name
                providers[name] = p
                models[name] = None
        else:
            from .run import PROVIDER_REGISTRY, _register_providers
            _register_providers()
            for name in self._provider_names:
                cls = PROVIDER_REGISTRY.get(name)
                if cls is None:
                    write(f"[red]  Unknown provider: {name}[/red]")
                    self._is_running = False
                    return
                try:
                    providers[name] = cls()
                except EnvironmentError as exc:
                    write(f"[red]  {exc}[/red]")
                    self._is_running = False
                    return
                models[name] = None

        # ── Run ──
        try:
            run_log = run_pipeline(
                idea=idea,
                rounds=self._rounds,
                providers=providers,
                models=models,
                judge_mode=self._judge_mode,
                on_event=on_event,
            )
        except RuntimeError as exc:
            write(f"\n[bold red]  Pipeline failed: {exc}[/bold red]")
            self._is_running = False
            return

        # ── Save log ──
        LOGS_DIR.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        log_path = LOGS_DIR / f"run_{timestamp}.json"
        log_path.write_text(run_log.model_dump_json(indent=2))
        write(f"\n[dim]  Log saved: {log_path}[/dim]")

        # ── Save history ──
        winner = run_log.decision.winner_idea if run_log.decision else "N/A"
        self.history_store.add_session({
            "id": f"run_{timestamp}",
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "idea": idea,
            "winner": winner,
            "rounds": self._rounds,
            "providers": list(self._provider_names),
            "judge_mode": self._judge_mode,
            "log_file": str(log_path),
        })
        self.call_from_thread(self._refresh_history)
        self._is_running = False

    # ── Shared rendering helpers ──────────────────────────────────

    @staticmethod
    def _write_score_line(log: RichLog, s: dict) -> None:
        parts = []
        for key, label in [("pain", "pain"), ("distribution", "dist"), ("mvp_speed", "mvp"),
                           ("defensibility", "def"), ("reg_risk_inverse", "reg")]:
            v = s.get(key, 0)
            color = "#00cc66" if v >= 7 else "#ccaa00" if v >= 4 else "#ff4444"
            parts.append(f"[{color}]{label}={v}[/{color}]")
        log.write(f"    Score: {' '.join(parts)}")

    @staticmethod
    def _write_decision(log: RichLog, d: dict) -> None:
        log.write(f"[bold #00cc66]{'=' * 54}[/bold #00cc66]")
        log.write(f"[bold #00cc66]  WINNER: {d.get('winner_idea', '?')}[/bold #00cc66]")
        log.write(f"[bold #00cc66]{'=' * 54}[/bold #00cc66]")

        for reason in d.get("why", [])[:6]:
            log.write(f"  [green]>[/green] {reason}")

        scope = d.get("scope_not", [])
        if scope:
            log.write(f"\n  [bold]Out of scope:[/bold]")
            for item in scope[:4]:
                log.write(f"  [dim]  x {item}[/dim]")

        tasks = d.get("two_week_plan", [])
        if tasks:
            log.write(f"\n  [bold]2-Week Plan ({len(tasks)} tasks):[/bold]")
            for task in tasks[:6]:
                p = task.get("priority", "?")
                color = {"P0": "#ff4444", "P1": "#ccaa00", "P2": "#4488ff"}.get(p, "white")
                owner = task.get("owner_agent", "?")
                hrs = task.get("estimate_hours", "?")
                log.write(f"  [{color}]  {p}[/{color}] {task.get('task', '')}  [dim]({owner}, {hrs}h)[/dim]")

        tests = d.get("next_48h_tests", [])
        if tests:
            log.write(f"\n  [bold]Next 48h:[/bold]")
            for t in tests:
                log.write(f"    -> {t}")

        risks = d.get("risk_register", [])
        if risks:
            log.write(f"\n  [bold]Risks ({len(risks)}):[/bold]")
            for r in risks:
                imp = r.get("impact", "?")
                lik = r.get("likelihood", "?")
                log.write(f"    [#ccaa00]![/#ccaa00] [{imp}/{lik}] {r.get('risk', '')}")
                log.write(f"      [dim]{r.get('mitigation', '')}[/dim]")

        log.write("")


def main() -> None:
    app = BrainStormApp()
    app.run()


if __name__ == "__main__":
    main()
