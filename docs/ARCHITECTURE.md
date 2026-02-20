# Multi-Agent Idea Lab — Architecture & Reference

## 1. Overview

BrainStorm is a multi-agent orchestration system that routes a raw business idea through
a panel of specialized LLM-powered agents — each running on a different provider
(OpenAI, Anthropic, Google Gemini) — then synthesizes their evaluations into a single
decision with a concrete 2-week execution plan.

```
User Input ("AI pet food subscription")
        │
        ▼
┌──────────────────────────────────────────────────────┐
│                   ORCHESTRATOR                       │
│  Rotates providers across roles each round           │
│                                                      │
│  Round 1:  openai→VentureBuilder                     │
│            anthropic→Skeptic                         │
│            gemini→Growth                             │
│                                                      │
│  Round 2:  anthropic→VentureBuilder                  │
│            gemini→Skeptic                            │
│            openai→Growth                             │
│                                                      │
│  ...cyclically for N rounds                          │
└──────────────────┬───────────────────────────────────┘
                   │
                   ▼
┌──────────────────────────────────────────────────────┐
│                 JUDGE PHASE                           │
│                                                      │
│  single mode:  One provider renders final Decision   │
│  ensemble mode: ALL providers vote, then aggregate   │
└──────────────────┬───────────────────────────────────┘
                   │
                   ▼
        Final Decision + 2-Week Plan
        Saved to logs/run_YYYYMMDD_HHMMSS.json
```

---

## 2. Agents

### 2.1 VentureBuilder

**Perspective:** Serial entrepreneur / YC partner.

Takes the raw idea and produces a fully fleshed-out evaluation: one-liner,
target user, assumptions, killer risks with cheap tests, MVP definition,
distribution channels, metrics, a 0-10 ScoreCard, and strategic notes.

**Prompt file:** `prompts/venture_builder.md`

### 2.2 Skeptic

**Perspective:** Ruthless due-diligence analyst.

Stress-tests the idea by finding fatal flaws, challenging assumptions about
market size and willingness to pay, highlighting regulatory and operational
risks. Scores tend to be lower than VentureBuilder's when the idea is weak.

**Prompt file:** `prompts/skeptic.md`

### 2.3 Growth

**Perspective:** Head of Growth at a high-growth startup.

Evaluates purely through the lens of customer acquisition: first 1,000 users,
viral loops, unit economics, channel ROI ranking, and growth experiments for
the first 2 weeks.

**Prompt file:** `prompts/growth.md`

### 2.4 Judge

**Perspective:** Final decision-maker.

Receives ALL evaluations from all rounds (all agents, all providers).
Picks the strongest idea formulation, explains why, defines scope exclusions,
and outputs a prioritized 2-week plan with P0/P1/P2 tasks, 48-hour tests,
and a risk register with stop conditions.

**Prompt file:** `prompts/judge.md`

---

## 3. Provider Adapters

All adapters implement the interface defined in `src/providers/base.py`:

```python
class Provider(ABC):
    name: str
    def generate(self, system: str, user: str, *,
                 model: str | None = None,
                 temperature: float = 0.7) -> str: ...
```

### 3.1 OpenAI (`src/providers/openai_provider.py`)

- Env var: `OPENAI_API_KEY`
- Default model: `gpt-4.1-mini`
- Uses `openai.OpenAI` SDK with chat completions.

### 3.2 Anthropic (`src/providers/anthropic_provider.py`)

- Env var: `ANTHROPIC_API_KEY`
- Default model: `claude-sonnet-4-5-20250929`
- Uses `anthropic.Anthropic` SDK with `messages.create`.

### 3.3 Gemini (`src/providers/gemini_provider.py`)

- Env var: `GOOGLE_API_KEY`
- Default model: `gemini-2.0-flash`
- Uses `google.genai.Client` SDK with `models.generate_content`.

### 3.4 Fake (`src/providers/fake_provider.py`)

- No env var required.
- Returns canned JSON responses for all agents.
- For Judge calls, cycles through 3 distinct decision variants
  (`_CANNED_DECISION`, `_CANNED_DECISION_B`, `_CANNED_DECISION_C`)
  so that ensemble dry-runs produce meaningfully different votes.

---

## 4. Orchestration Engine

### 4.1 Provider Rotation

The three evaluation roles (VentureBuilder, Skeptic, Growth) are assigned to
providers via cyclic rotation:

```
Round R, Role index I → Provider index = (I + R-1) % len(providers)
```

This ensures every provider plays every role across enough rounds. With 3
providers and 3 rounds, each provider plays each role exactly once.

| Round | VentureBuilder | Skeptic   | Growth  |
|-------|---------------|-----------|---------|
| 1     | openai        | anthropic | gemini  |
| 2     | anthropic     | gemini    | openai  |
| 3     | gemini        | openai    | anthropic|

### 4.2 Single Judge Mode (`--judge_mode single`)

One provider runs the Judge agent once:

1. Select provider: `--judge_provider` flag, else `openai` if available,
   else first in the list.
2. Judge receives all evaluations from all rounds as JSON context.
3. Returns a single `Decision` object.
4. Temperature is set to 0.3 for more deterministic output.

### 4.3 Ensemble Judge Mode (`--judge_mode ensemble`)

All providers in the `--providers` list each run the Judge agent:

1. Each provider independently receives the same evaluation context.
2. Each produces its own `Decision` object.
3. Individual decisions are stored as `JudgeVote` objects.
4. The `aggregate_decisions()` function merges them into one final `Decision`.
5. If a provider fails, it is skipped (with a logged warning).
   If ALL fail, the pipeline raises an error.

### 4.4 Aggregation Algorithm

The `aggregate_decisions()` function in `src/orchestrator.py` implements:

**1. Winner Idea — Majority Vote**

Count occurrences of each `winner_idea` string. The idea with the highest
count wins. Tiebreakers:
- First: Sum of `ScoreCard` values from the round evaluations for each idea.
- Second: Provider order (first provider in CLI `--providers` list wins).

**2. Why — Deduplicated Union from Winners**

Collect all `why` reasons from Decisions that voted for the winning idea.
Deduplicate while preserving insertion order.

**3. Scope Not — Full Union**

Union of all `scope_not` entries from all Decisions, deduplicated.

**4. Two-Week Plan — Deduplicate by Task Name**

Merge all `PlanTask` objects. When two tasks share the same `task` string:
- Keep the one with higher priority (P0 > P1 > P2).
- If same priority, keep the first encountered.

**5. Next 48h Tests — Full Union**

Union of all `next_48h_tests`, deduplicated.

**6. Risk Register — Merge by Risk String**

Group `RiskRegisterEntry` objects by their `risk` field. For each group:
- `impact`: Take the highest (high > medium > low).
- `likelihood`: Take the highest.
- `mitigation`: Concatenate distinct mitigations with ` / `.
- `stop_condition`: Concatenate distinct stop conditions with ` / `.

---

## 5. Data Contracts

All contracts are Pydantic v2 models in `src/schemas.py`.

### 5.1 ScoreCard

Five dimensions, each scored 0-10:

| Field              | Measures                                      |
|--------------------|-----------------------------------------------|
| `pain`             | How badly does the user need this?            |
| `distribution`     | How easy is it to reach users?                |
| `mvp_speed`        | How fast can a testable MVP be built?         |
| `defensibility`    | Moats, network effects, switching costs       |
| `reg_risk_inverse` | 10 = no regulatory risk, 0 = heavy regulation |

### 5.2 IdeaEvaluation

Output of VentureBuilder, Skeptic, and Growth agents per round:

```
idea, one_liner, target_user, assumptions[],
killer_risks[{risk, test}], mvp, channels[],
metrics[], score: ScoreCard, notes
```

### 5.3 Decision

Output of the Judge agent:

```
winner_idea, why[], scope_not[],
two_week_plan[PlanTask], next_48h_tests[],
risk_register[RiskRegisterEntry]
```

### 5.4 PlanTask

```
task, priority (P0|P1|P2),
owner_agent (VentureBuilder|Skeptic|Growth|Judge),
acceptance_criteria, estimate_hours, dependencies[]
```

### 5.5 RiskRegisterEntry

```
risk, impact (low|medium|high),
likelihood (low|medium|high),
mitigation, stop_condition
```

### 5.6 RunLog

Full artifact saved per run:

```
idea, rounds, providers[], models{},
judge_mode, agent_calls[AgentCall],
decision_call, decision,
judge_votes[JudgeVote],        # ensemble only
aggregated_decision             # ensemble only
```

---

## 6. Error Handling

### 6.1 JSON Repair Retry

Every agent call follows this flow:

1. Send system prompt + user message to the provider.
2. Parse the raw response as JSON.
3. Validate against the Pydantic schema.
4. **If parsing or validation fails:** Retry once with a repair prompt:
   `"Your previous response was not valid JSON. Return ONLY valid JSON..."`
   with lower temperature (current - 0.3, minimum 0.2).
5. **If retry also fails:** Raise `RuntimeError` with the raw output excerpt.

### 6.2 Provider Key Errors

Each provider adapter checks its environment variable on `__init__`.
If the key is missing, it raises `EnvironmentError` with a clear message
indicating which variable to set.

### 6.3 Ensemble Partial Failures

In ensemble mode, if one Judge call fails, it is skipped (logged as error).
The aggregation proceeds with the remaining votes. Only if ALL votes fail
does the pipeline raise a `RuntimeError`.

---

## 7. Logging

### 7.1 Run Artifacts

Every run saves a full JSON artifact to `logs/run_YYYYMMDD_HHMMSS.json`.

Contents:
- Input parameters (idea, rounds, providers, models, judge_mode).
- Every agent call: system prompt, user message, raw output, parsed object,
  any errors.
- For single mode: `decision_call` + `decision`.
- For ensemble mode: `judge_votes[]` (individual) + `aggregated_decision`.
- The legacy `decision` field is always populated for backward compatibility.

### 7.2 Console Logging

Python `logging` module at INFO level shows round progression,
agent-provider assignments, and judge execution in real-time.

---

## 8. Streaming Events (on_event callback)

The orchestrator's `run_pipeline()` accepts an optional `on_event` callback
for real-time UI updates. Events emitted:

| Event Type          | Fields                                          |
|--------------------|-------------------------------------------------|
| `round_start`      | `round`                                         |
| `agent_start`      | `round`, `role`, `provider`, `model`            |
| `agent_done`       | `round`, `role`, `provider`, `evaluation` dict  |
| `judge_phase_start` | `mode`, `providers[]`                          |
| `judge_start`      | `provider`                                      |
| `judge_done`       | `provider`, `decision` dict                     |
| `judge_aggregated` | `decision` dict                                 |

The CLI ignores these (no callback passed). The TUI uses them for real-time
display of each agent's thought process.

---

## 9. CLI Reference

```
python -m src --idea "..." [options]
```

| Flag               | Type   | Default                       | Description                       |
|--------------------|--------|-------------------------------|-----------------------------------|
| `--idea`           | str    | (required)                    | Business idea to evaluate         |
| `--rounds`         | int    | 2                             | Number of evaluation rounds       |
| `--providers`      | csv    | openai,anthropic,gemini       | Provider names                    |
| `--models`         | csv    | (provider defaults)           | Model overrides per provider      |
| `--judge_provider` | str    | openai or first available     | Provider for single judge mode    |
| `--judge_mode`     | choice | ensemble                      | `single` or `ensemble`            |
| `--dry_run`        | str    | false                         | Use fake provider (true/false)    |

---

## 10. TUI Reference

```
python -m src.tui
```

An interactive terminal UI built with Textual. Features:

- **Real-time agent activity:** Watch each agent's thought process as it
  evaluates the idea — scores, one-liners, risks, and notes stream in live.
- **Chat history:** Left sidebar shows all previous runs. Click any entry
  to review its full evaluation and decision.
- **Configurable settings:** Toggle rounds, judge mode, and dry-run mode
  with keyboard shortcuts.
- **Local storage:** History is persisted in `data/history.json` and full
  logs in `logs/`.

### Keyboard Shortcuts

| Key     | Action                    |
|---------|---------------------------|
| Enter   | Submit idea for evaluation|
| F2      | Toggle judge mode         |
| F3      | Toggle dry run / live     |
| F4      | Cycle rounds (1-5)        |
| Ctrl+L  | Clear the activity log    |
| Ctrl+C  | Quit                      |

---

## 11. Configuration

### Environment Variables (`.env`)

```
OPENAI_API_KEY=sk-...
ANTHROPIC_API_KEY=sk-ant-...
GOOGLE_API_KEY=AI...
```

Copy `.env.example` to `.env` and fill in your keys. Only the providers
you list in `--providers` need valid keys. Use `--dry_run true` or the TUI's
dry-run mode to test without any keys.

### Default Models

| Provider  | Default Model              | Override Example                      |
|-----------|---------------------------|---------------------------------------|
| openai    | gpt-4.1-mini              | `--models openai=gpt-4.1`            |
| anthropic | claude-sonnet-4-5-20250929| `--models anthropic=claude-opus-4-0-20250514`|
| gemini    | gemini-2.0-flash          | `--models gemini=gemini-1.5-pro`      |
