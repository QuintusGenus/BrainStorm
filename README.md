# Multi-Agent Idea Lab

Orchestrate multiple LLM providers (OpenAI, Anthropic, Google Gemini) to generate, critique, and plan business ideas through a multi-agent pipeline.

## Agents

| Agent | Role |
|-------|------|
| **VentureBuilder** | Fleshes out the idea into a concrete evaluation |
| **Skeptic** | Stress-tests the idea and finds failure modes |
| **Growth** | Evaluates go-to-market and distribution potential |
| **Judge** | Synthesizes all evaluations, picks a winner, produces a 2-week plan |

## Setup

```bash
# 1. Install dependencies
pip install -e .

# 2. Configure API keys
cp .env.example .env
# Edit .env and add your API keys

# 3. Run
python -m src --idea "AI-powered pet food subscription" --rounds 2 --providers openai,anthropic,gemini
```

## CLI Options

| Flag | Description | Default |
|------|-------------|---------|
| `--idea` | Business idea to evaluate (required) | — |
| `--rounds` | Number of evaluation rounds | `2` |
| `--providers` | Comma-separated provider names | `openai,anthropic,gemini` |
| `--models` | Model overrides: `openai=gpt-4.1-mini,anthropic=claude-sonnet-4-5-20250929` | provider defaults |
| `--judge_provider` | Provider for the Judge agent | `openai` (or first available) |
| `--dry_run` | Use fake provider for testing (`true`/`false`) | `false` |

## Examples

```bash
# Dry run (no API keys needed)
python -m src --idea "Marketplace for freelance chefs" --rounds 2 --dry_run true

# Single provider
python -m src --idea "B2B SaaS for restaurant inventory" --rounds 1 --providers openai

# Custom models
python -m src --idea "AI tutoring app" --rounds 3 --models openai=gpt-4.1,anthropic=claude-sonnet-4-5-20250929,gemini=gemini-2.0-flash
```

## Output

- **Console**: Human-friendly summary with winner, reasoning, plan table, and risks.
- **Log file**: `logs/run_YYYYMMDD_HHMMSS.json` — full artifact with all prompts, raw outputs, parsed objects, and decision.

## Project Structure

```
├── pyproject.toml
├── .env.example
├── README.md
├── prompts/
│   ├── venture_builder.md
│   ├── skeptic.md
│   ├── growth.md
│   └── judge.md
├── src/
│   ├── __init__.py
│   ├── __main__.py
│   ├── run.py
│   ├── orchestrator.py
│   ├── schemas.py
│   └── providers/
│       ├── __init__.py
│       ├── base.py
│       ├── openai_provider.py
│       ├── anthropic_provider.py
│       ├── gemini_provider.py
│       └── fake_provider.py
└── logs/
```
