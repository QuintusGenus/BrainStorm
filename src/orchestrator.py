"""Core orchestrator: rotates providers across agent roles and runs the pipeline."""

from __future__ import annotations

import json
import logging
from collections import Counter
from pathlib import Path
from typing import Any, Callable

from pydantic import ValidationError

from .providers.base import Provider

from .schemas import AgentCall, Decision, IdeaEvaluation, JudgeVote, PlanTask, RiskRegisterEntry, RunLog

logger = logging.getLogger(__name__)

ROLES = ["VentureBuilder", "Skeptic", "Growth"]
PROMPTS_DIR = Path(__file__).resolve().parent.parent / "prompts"
PROMPT_FILES = {
    "VentureBuilder": "venture_builder.md",
    "Skeptic": "skeptic.md",
    "Growth": "growth.md",
    "Critic": "critic.md",
    "Judge": "judge.md",
}


def _load_prompt(role: str) -> str:
    path = PROMPTS_DIR / PROMPT_FILES[role]
    return path.read_text()


def _strip_markdown_fences(raw: str) -> str:
    """Remove ```json ... ``` wrappers if present."""
    text = raw.strip()
    if text.startswith("```"):
        # Remove first line (```json or ```)
        lines = text.split("\n", 1)
        text = lines[1] if len(lines) > 1 else ""
        # Remove trailing ```
        if text.rstrip().endswith("```"):
            text = text.rstrip()[:-3].rstrip()
    return text


def _parse_json(raw: str) -> dict[str, Any]:
    cleaned = _strip_markdown_fences(raw)
    return json.loads(cleaned)


def _call_agent(
    provider: Provider,
    role: str,
    idea: str,
    model: str | None,
    temperature: float,
    extra_context: str = "",
    round_num: int = 0,
) -> AgentCall:
    """Call a single agent and return a structured log entry."""
    system_prompt = _load_prompt(role)
    user_message = f"Business idea: {idea}"
    if extra_context:
        user_message += f"\n\n{extra_context}"

    raw_output = provider.generate(system_prompt, user_message, model=model, temperature=temperature)
    model_used = model or "(provider default)"

    call = AgentCall(
        round=round_num,
        role=role,
        provider=provider.name,
        model=model_used,
        system_prompt=system_prompt,
        user_message=user_message,
        raw_output=raw_output,
    )

    # Try parsing
    try:
        data = _parse_json(raw_output)
        if role == "Judge":
            Decision.model_validate(data)
        else:
            IdeaEvaluation.model_validate(data)
        call.parsed = IdeaEvaluation.model_validate(data) if role != "Judge" else None
    except (json.JSONDecodeError, ValidationError) as exc:
        logger.warning("Parse failed for %s/%s (round %d): %s — retrying", role, provider.name, round_num, exc)
        # Retry with repair prompt
        repair_prompt = (
            "Your previous response was not valid JSON. "
            "Return ONLY valid JSON matching the schema. No markdown fences, no extra text.\n\n"
            f"Original request:\n{user_message}"
        )
        raw_output_retry = provider.generate(system_prompt, repair_prompt, model=model, temperature=max(0.2, temperature - 0.3))
        call.raw_output = raw_output_retry

        try:
            data = _parse_json(raw_output_retry)
            if role == "Judge":
                Decision.model_validate(data)
            else:
                parsed = IdeaEvaluation.model_validate(data)
                call.parsed = parsed
        except (json.JSONDecodeError, ValidationError) as retry_exc:
            call.error = f"JSON parse failed after retry: {retry_exc}"
            raise RuntimeError(
                f"Agent {role} ({provider.name}) failed to produce valid JSON after retry.\n"
                f"Error: {retry_exc}\n"
                f"Raw output:\n{raw_output_retry[:500]}"
            ) from retry_exc

    return call, data  # type: ignore[return-value]


_SEVERITY_ORDER = {"low": 0, "medium": 1, "high": 2}
_PRIORITY_ORDER = {"P0": 0, "P1": 1, "P2": 2}


def aggregate_decisions(
    votes: list[JudgeVote],
    provider_order: list[str],
    all_evaluations: list[dict] | None = None,
) -> Decision:
    """Merge multiple Judge Decisions into one via majority-vote + union logic.

    Args:
        votes: Individual JudgeVote objects (one per provider).
        provider_order: Provider names in CLI order (used for tiebreaking).
        all_evaluations: Round evaluations (used for score-based tiebreaking).
    """
    if len(votes) == 1:
        return votes[0].decision

    decisions = [v.decision for v in votes]

    # ── 1. winner_idea (majority vote) ─────────────────────────────
    idea_counts: Counter[str] = Counter(d.winner_idea for d in decisions)
    max_count = idea_counts.most_common(1)[0][1]
    tied_ideas = [idea for idea, cnt in idea_counts.items() if cnt == max_count]

    if len(tied_ideas) == 1:
        winner_idea = tied_ideas[0]
    else:
        # Tiebreak: highest sum of ScoreCard values from evaluations
        idea_scores: dict[str, int] = {}
        if all_evaluations:
            for ev in all_evaluations:
                evaluation = ev.get("evaluation", {})
                score = evaluation.get("score", {})
                idea_text = evaluation.get("idea", "")
                total = sum(score.get(k, 0) for k in ("pain", "distribution", "mvp_speed", "defensibility", "reg_risk_inverse"))
                idea_scores[idea_text] = idea_scores.get(idea_text, 0) + total

        best_score = -1
        winner_idea = tied_ideas[0]  # fallback to first
        for idea in tied_ideas:
            if idea_scores.get(idea, 0) > best_score:
                best_score = idea_scores[idea]
                winner_idea = idea

        # If still tied (scores equal or no evaluations), use provider order
        if sum(1 for i in tied_ideas if idea_scores.get(i, 0) == best_score) > 1:
            for prov_name in provider_order:
                for v in votes:
                    if v.provider == prov_name and v.decision.winner_idea in tied_ideas:
                        winner_idea = v.decision.winner_idea
                        break
                else:
                    continue
                break

    # ── 2. why (from winning voters, deduplicated) ─────────────────
    why: list[str] = []
    seen_why: set[str] = set()
    for d in decisions:
        if d.winner_idea == winner_idea:
            for reason in d.why:
                if reason not in seen_why:
                    why.append(reason)
                    seen_why.add(reason)

    # ── 3. scope_not (union, deduplicated) ─────────────────────────
    scope_not: list[str] = []
    seen_scope: set[str] = set()
    for d in decisions:
        for item in d.scope_not:
            if item not in seen_scope:
                scope_not.append(item)
                seen_scope.add(item)

    # ── 4. two_week_plan (dedupe by task, prefer higher priority) ──
    task_map: dict[str, PlanTask] = {}
    for d in decisions:
        for pt in d.two_week_plan:
            existing = task_map.get(pt.task)
            if existing is None:
                task_map[pt.task] = pt
            elif _PRIORITY_ORDER.get(pt.priority, 9) < _PRIORITY_ORDER.get(existing.priority, 9):
                task_map[pt.task] = pt
    two_week_plan = list(task_map.values())

    # ── 5. next_48h_tests (union, deduplicated) ───────────────────
    tests: list[str] = []
    seen_tests: set[str] = set()
    for d in decisions:
        for t in d.next_48h_tests:
            if t not in seen_tests:
                tests.append(t)
                seen_tests.add(t)

    # ── 6. risk_register (merge by risk string) ───────────────────
    risk_groups: dict[str, list[RiskRegisterEntry]] = {}
    for d in decisions:
        for r in d.risk_register:
            risk_groups.setdefault(r.risk, []).append(r)

    risk_register: list[RiskRegisterEntry] = []
    for risk_text, entries in risk_groups.items():
        impact = max(entries, key=lambda e: _SEVERITY_ORDER.get(e.impact, 0)).impact
        likelihood = max(entries, key=lambda e: _SEVERITY_ORDER.get(e.likelihood, 0)).likelihood
        mitigations = list(dict.fromkeys(e.mitigation for e in entries))
        stop_conditions = list(dict.fromkeys(e.stop_condition for e in entries))
        risk_register.append(RiskRegisterEntry(
            risk=risk_text,
            impact=impact,
            likelihood=likelihood,
            mitigation=" / ".join(mitigations),
            stop_condition=" / ".join(stop_conditions),
        ))

    return Decision(
        winner_idea=winner_idea,
        why=why,
        scope_not=scope_not,
        two_week_plan=two_week_plan,
        next_48h_tests=tests,
        risk_register=risk_register,
    )


def run_pipeline(
    idea: str,
    rounds: int,
    providers: dict[str, Provider],
    models: dict[str, str | None],
    judge_provider_name: str | None = None,
    judge_mode: str = "ensemble",
    on_event: Callable[[dict], None] | None = None,
) -> RunLog:
    """Execute the full multi-agent pipeline and return the run log.

    Args:
        on_event: Optional callback fired at each pipeline step.  The TUI
            uses this for real-time display; the CLI ignores it (None).
    """
    def _emit(event: dict) -> None:
        if on_event is not None:
            on_event(event)

    provider_names = list(providers.keys())
    run_log = RunLog(
        idea=idea,
        rounds=rounds,
        providers=provider_names,
        models={k: v or "(default)" for k, v in models.items()},
    )

    all_evaluations: list[dict] = []

    # ── Independent Decision Tree mode ──
    if judge_mode == "independent":
        run_log.judge_mode = "independent"

        # Phase 1 — Independent Evaluation
        logger.info("── Phase 1: Independent Evaluation ──")
        _emit({"type": "independent_phase_start", "phase": 1, "phase_name": "Independent Evaluation"})
        phase1_data: dict[str, dict] = {}

        for prov_name in provider_names:
            provider = providers[prov_name]
            model = models.get(prov_name)
            logger.info("  Independent → %s (%s)", prov_name, model or "default")
            _emit({"type": "agent_start", "round": 0, "role": "Independent", "provider": prov_name, "model": model or "default"})

            call, data = _call_agent(
                provider=provider, role=ROLES[0], idea=idea,
                model=model, temperature=0.7, round_num=0,
            )
            run_log.agent_calls.append(call)
            phase1_data[prov_name] = data
            all_evaluations.append({"phase": 1, "role": "Independent", "provider": prov_name, "evaluation": data})
            _emit({"type": "agent_done", "round": 0, "role": "Independent", "provider": prov_name, "evaluation": data})

        # Phase 2 — Cross-Critique
        logger.info("── Phase 2: Cross-Critique ──")
        _emit({"type": "independent_phase_start", "phase": 2, "phase_name": "Cross-Critique"})
        phase2_data: dict[str, dict] = {}

        for prov_name in provider_names:
            provider = providers[prov_name]
            model = models.get(prov_name)
            others = [{"provider": k, "evaluation": v} for k, v in phase1_data.items() if k != prov_name]
            critique_context = (
                f"Your original evaluation:\n{json.dumps(phase1_data[prov_name], indent=2)}\n\n"
                f"Other panelists' evaluations:\n{json.dumps(others, indent=2)}"
            )
            logger.info("  Critic → %s (%s)", prov_name, model or "default")
            _emit({"type": "agent_start", "round": 0, "role": "Critic", "provider": prov_name, "model": model or "default"})

            call, data = _call_agent(
                provider=provider, role="Critic", idea=idea,
                model=model, temperature=0.5, extra_context=critique_context, round_num=0,
            )
            run_log.agent_calls.append(call)
            phase2_data[prov_name] = data
            all_evaluations.append({"phase": 2, "role": "Critic", "provider": prov_name, "evaluation": data})
            _emit({"type": "agent_done", "round": 0, "role": "Critic", "provider": prov_name, "evaluation": data})

        # Phase 3 — Convergence
        logger.info("── Phase 3: Convergence ──")
        _emit({"type": "independent_phase_start", "phase": 3, "phase_name": "Convergence"})
        convergence_context = json.dumps({
            "phase1_evaluations": [{"provider": k, "evaluation": v} for k, v in phase1_data.items()],
            "phase2_critiques": [{"provider": k, "refined_evaluation": v} for k, v in phase2_data.items()],
        }, indent=2)
        convergence_extra = (
            f"Here are all evaluations from Phase 1 (independent) and Phase 2 (cross-critique):\n\n"
            f"{convergence_context}"
        )

        judge_votes: list[JudgeVote] = []
        failures: list[str] = []

        for prov_name in provider_names:
            provider = providers[prov_name]
            judge_model = models.get(prov_name)
            logger.info("  Convergence → %s (%s)", prov_name, judge_model or "default")
            _emit({"type": "judge_start", "provider": prov_name})

            try:
                call, data = _call_agent(
                    provider=provider, role="Judge", idea=idea,
                    model=judge_model, temperature=0.3, extra_context=convergence_extra, round_num=0,
                )
                decision = Decision.model_validate(data)
                judge_votes.append(JudgeVote(provider=prov_name, call=call, decision=decision))
                _emit({"type": "judge_done", "provider": prov_name, "decision": data})
            except RuntimeError as exc:
                logger.error("  Convergence failed for %s: %s", prov_name, exc)
                failures.append(f"{prov_name}: {exc}")

        if not judge_votes:
            raise RuntimeError("Independent convergence failed — all providers errored.\n" + "\n".join(failures))

        run_log.judge_votes = judge_votes
        aggregated = aggregate_decisions(judge_votes, provider_names, all_evaluations)
        run_log.aggregated_decision = aggregated
        run_log.decision = aggregated
        run_log.decision_call = judge_votes[0].call
        _emit({"type": "judge_aggregated", "decision": aggregated.model_dump()})
        return run_log

    # ── Standard round-based pipeline (single / ensemble) ──
    for round_idx in range(rounds):
        round_num = round_idx + 1
        logger.info("── Round %d ──", round_num)
        _emit({"type": "round_start", "round": round_num})

        for role_idx, role in enumerate(ROLES):
            # Rotate: in round R, role_idx maps to provider (role_idx + R) % len(providers)
            prov_idx = (role_idx + round_idx) % len(provider_names)
            prov_name = provider_names[prov_idx]
            provider = providers[prov_name]
            model = models.get(prov_name)

            logger.info("  %s → %s (%s)", role, prov_name, model or "default")
            _emit({"type": "agent_start", "round": round_num, "role": role, "provider": prov_name, "model": model or "default"})

            call, data = _call_agent(
                provider=provider,
                role=role,
                idea=idea,
                model=model,
                temperature=0.7,
                round_num=round_num,
            )
            run_log.agent_calls.append(call)
            all_evaluations.append({"round": round_num, "role": role, "provider": prov_name, "evaluation": data})
            _emit({"type": "agent_done", "round": round_num, "role": role, "provider": prov_name, "evaluation": data})

    # ── Judge phase ──
    evaluations_json = json.dumps(all_evaluations, indent=2)
    extra = f"Here are all evaluations from the panel across {rounds} round(s):\n\n{evaluations_json}"

    run_log.judge_mode = judge_mode
    _emit({"type": "judge_phase_start", "mode": judge_mode, "providers": provider_names})

    if judge_mode == "single":
        # Original single-judge behavior
        if judge_provider_name and judge_provider_name in providers:
            judge_prov = providers[judge_provider_name]
        elif "openai" in providers:
            judge_prov = providers["openai"]
        else:
            judge_prov = providers[provider_names[0]]

        judge_model = models.get(judge_prov.name)
        logger.info("── Judge [single] (%s) ──", judge_prov.name)
        _emit({"type": "judge_start", "provider": judge_prov.name})

        judge_call, judge_data = _call_agent(
            provider=judge_prov,
            role="Judge",
            idea=idea,
            model=judge_model,
            temperature=0.3,
            extra_context=extra,
            round_num=0,
        )
        run_log.decision_call = judge_call
        run_log.decision = Decision.model_validate(judge_data)
        _emit({"type": "judge_done", "provider": judge_prov.name, "decision": judge_data})
        _emit({"type": "judge_aggregated", "decision": judge_data})

    else:
        # Ensemble: run Judge once per provider, then aggregate
        logger.info("── Judge [ensemble] across %d providers ──", len(provider_names))
        judge_votes_ens: list[JudgeVote] = []
        failures_ens: list[str] = []

        for prov_name in provider_names:
            provider = providers[prov_name]
            judge_model = models.get(prov_name)
            logger.info("  Judge → %s (%s)", prov_name, judge_model or "default")
            _emit({"type": "judge_start", "provider": prov_name})

            try:
                call, data = _call_agent(
                    provider=provider,
                    role="Judge",
                    idea=idea,
                    model=judge_model,
                    temperature=0.3,
                    extra_context=extra,
                    round_num=0,
                )
                decision = Decision.model_validate(data)
                judge_votes_ens.append(JudgeVote(provider=prov_name, call=call, decision=decision))
                _emit({"type": "judge_done", "provider": prov_name, "decision": data})
            except RuntimeError as exc:
                logger.error("  Judge call failed for %s: %s", prov_name, exc)
                failures_ens.append(f"{prov_name}: {exc}")

        if not judge_votes_ens:
            raise RuntimeError(
                f"Ensemble judging failed — all providers errored.\n"
                + "\n".join(failures_ens)
            )

        run_log.judge_votes = judge_votes_ens
        aggregated = aggregate_decisions(judge_votes_ens, provider_names, all_evaluations)
        run_log.aggregated_decision = aggregated
        run_log.decision = aggregated
        run_log.decision_call = judge_votes_ens[0].call
        _emit({"type": "judge_aggregated", "decision": aggregated.model_dump()})

    return run_log
