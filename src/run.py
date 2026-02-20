"""CLI entrypoint for the Multi-Agent Idea Lab."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from .orchestrator import run_pipeline
from .providers.base import Provider

console = Console()

LOGS_DIR = Path(__file__).resolve().parent.parent / "logs"

PROVIDER_REGISTRY: dict[str, type] = {}


def _register_providers() -> None:
    """Lazy-import provider classes so missing SDK doesn't crash the whole CLI."""
    from .providers.openai_provider import OpenAIProvider
    from .providers.anthropic_provider import AnthropicProvider
    from .providers.gemini_provider import GeminiProvider
    from .providers.fake_provider import FakeProvider

    PROVIDER_REGISTRY["openai"] = OpenAIProvider
    PROVIDER_REGISTRY["anthropic"] = AnthropicProvider
    PROVIDER_REGISTRY["gemini"] = GeminiProvider
    PROVIDER_REGISTRY["fake"] = FakeProvider


def _parse_models(raw: str | None) -> dict[str, str]:
    """Parse 'openai=gpt-4.1-mini,anthropic=claude-sonnet-4-5-20250929' into a dict."""
    if not raw:
        return {}
    mapping: dict[str, str] = {}
    for pair in raw.split(","):
        if "=" not in pair:
            continue
        key, val = pair.split("=", 1)
        mapping[key.strip()] = val.strip()
    return mapping


def _save_log(run_log, timestamp: str) -> Path:
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    path = LOGS_DIR / f"run_{timestamp}.json"
    path.write_text(run_log.model_dump_json(indent=2))
    return path


def _print_summary(run_log) -> None:
    decision = run_log.decision
    if not decision:
        console.print("[red]No decision was produced.[/red]")
        return

    console.print()

    # Show ensemble vote breakdown when applicable
    if run_log.judge_votes:
        console.print(f"\n[bold]Judge mode:[/bold] ensemble ({len(run_log.judge_votes)} votes)")
        for v in run_log.judge_votes:
            console.print(f"  {v.provider} voted → [cyan]{v.decision.winner_idea}[/cyan]")

    console.print(Panel(f"[bold green]{decision.winner_idea}[/bold green]", title="Winner Idea"))

    # Why
    console.print("\n[bold]Why this idea wins:[/bold]")
    for reason in decision.why:
        console.print(f"  • {reason}")

    # Plan table
    console.print()
    table = Table(title="2-Week Plan (top tasks)", show_lines=True)
    table.add_column("Priority", style="bold")
    table.add_column("Task")
    table.add_column("Owner")
    table.add_column("Hours", justify="right")
    table.add_column("Acceptance Criteria")

    for task in decision.two_week_plan[:7]:
        color = {"P0": "red", "P1": "yellow", "P2": "blue"}.get(task.priority, "white")
        table.add_row(
            f"[{color}]{task.priority}[/{color}]",
            task.task,
            task.owner_agent,
            str(task.estimate_hours),
            task.acceptance_criteria,
        )
    console.print(table)

    # Next 48h
    console.print("\n[bold]Next 48h tests:[/bold]")
    for test in decision.next_48h_tests:
        console.print(f"  → {test}")

    # Risks
    if decision.risk_register:
        console.print("\n[bold]Risk register:[/bold]")
        for r in decision.risk_register:
            console.print(f"  ⚠ [{r.impact}/{r.likelihood}] {r.risk} — {r.mitigation}")

    console.print()


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="python -m src",
        description="Multi-Agent Idea Lab: orchestrate LLM providers to evaluate business ideas.",
    )
    p.add_argument("--idea", required=True, help="The business idea to evaluate.")
    p.add_argument("--rounds", type=int, default=2, help="Number of evaluation rounds (default: 2).")
    p.add_argument("--providers", default="openai,anthropic,gemini", help="Comma-separated provider names.")
    p.add_argument("--models", default=None, help="Optional model overrides: openai=gpt-4.1-mini,anthropic=...")
    p.add_argument("--judge_provider", default=None, help="Provider to use for the Judge agent (single mode).")
    p.add_argument("--judge_mode", default="ensemble", choices=["single", "ensemble", "independent"],
                    help="Judge mode: 'single' (one provider), 'ensemble' (all vote), or 'independent' (eval→critique→converge). Default: ensemble.")
    p.add_argument("--dry_run", default="false", help="Use fake provider for testing (true/false).")
    return p


def main(argv: list[str] | None = None) -> None:
    load_dotenv()
    _register_providers()

    parser = build_parser()
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%H:%M:%S",
    )

    dry_run = args.dry_run.lower() in ("true", "1", "yes")
    provider_names = [p.strip() for p in args.providers.split(",")]
    model_overrides = _parse_models(args.models)

    # Build providers
    providers: dict[str, Provider] = {}
    for name in provider_names:
        if dry_run:
            from .providers.fake_provider import FakeProvider
            providers[name] = FakeProvider()
            providers[name].name = name  # pretend to be the real one for log clarity
        else:
            cls = PROVIDER_REGISTRY.get(name)
            if cls is None:
                console.print(f"[red]Unknown provider: {name}[/red]")
                sys.exit(1)
            try:
                providers[name] = cls()
            except EnvironmentError as exc:
                console.print(f"[red]{exc}[/red]")
                sys.exit(1)

    models: dict[str, str | None] = {name: model_overrides.get(name) for name in provider_names}

    console.print(Panel(
        f"[bold]Idea:[/bold] {args.idea}\n"
        f"[bold]Rounds:[/bold] {args.rounds}\n"
        f"[bold]Providers:[/bold] {', '.join(provider_names)}\n"
        f"[bold]Judge mode:[/bold] {args.judge_mode}\n"
        f"[bold]Dry run:[/bold] {dry_run}",
        title="Multi-Agent Idea Lab",
    ))

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    try:
        run_log = run_pipeline(
            idea=args.idea,
            rounds=args.rounds,
            providers=providers,
            models=models,
            judge_provider_name=args.judge_provider,
            judge_mode=args.judge_mode,
        )
    except RuntimeError as exc:
        console.print(f"[red]Pipeline failed:[/red] {exc}")
        sys.exit(1)

    log_path = _save_log(run_log, timestamp)
    console.print(f"\n[dim]Full run log saved to:[/dim] {log_path}")

    _print_summary(run_log)
