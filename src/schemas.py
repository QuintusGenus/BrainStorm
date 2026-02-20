"""Pydantic data contracts for the Multi-Agent Idea Lab."""

from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field


# ── Shared primitives ──────────────────────────────────────────────

class RiskTest(BaseModel):
    risk: str
    test: str


class ScoreCard(BaseModel):
    pain: int = Field(..., ge=0, le=10)
    distribution: int = Field(..., ge=0, le=10)
    mvp_speed: int = Field(..., ge=0, le=10)
    defensibility: int = Field(..., ge=0, le=10)
    reg_risk_inverse: int = Field(..., ge=0, le=10)


# ── Round-level output (VentureBuilder / Skeptic / Growth) ─────────

class IdeaEvaluation(BaseModel):
    idea: str
    one_liner: str
    target_user: str
    assumptions: list[str]
    killer_risks: list[RiskTest]
    mvp: str
    channels: list[str]
    metrics: list[str]
    score: ScoreCard
    notes: str


# ── Final decision output (Judge) ─────────────────────────────────

class Priority(str, Enum):
    P0 = "P0"
    P1 = "P1"
    P2 = "P2"


class OwnerAgent(str, Enum):
    VentureBuilder = "VentureBuilder"
    Skeptic = "Skeptic"
    Growth = "Growth"
    Judge = "Judge"


class PlanTask(BaseModel):
    task: str
    priority: Literal["P0", "P1", "P2"]
    owner_agent: Literal["VentureBuilder", "Skeptic", "Growth", "Judge"]
    acceptance_criteria: str
    estimate_hours: int
    dependencies: list[str]


class RiskRegisterEntry(BaseModel):
    risk: str
    impact: Literal["low", "medium", "high"]
    likelihood: Literal["low", "medium", "high"]
    mitigation: str
    stop_condition: str


class Decision(BaseModel):
    winner_idea: str
    why: list[str]
    scope_not: list[str]
    two_week_plan: list[PlanTask]
    next_48h_tests: list[str]
    risk_register: list[RiskRegisterEntry]


# ── Run log artifact ──────────────────────────────────────────────

class AgentCall(BaseModel):
    round: int
    role: str
    provider: str
    model: str
    system_prompt: str
    user_message: str
    raw_output: str
    parsed: IdeaEvaluation | None = None
    error: str | None = None


class JudgeVote(BaseModel):
    """One judge provider's individual Decision plus metadata."""
    provider: str
    call: AgentCall
    decision: Decision


class RunLog(BaseModel):
    idea: str
    rounds: int
    providers: list[str]
    models: dict[str, str]
    judge_mode: str = "single"
    agent_calls: list[AgentCall] = []
    # single-judge (backward compat)
    decision_call: AgentCall | None = None
    decision: Decision | None = None
    # ensemble-judge
    judge_votes: list[JudgeVote] = []
    aggregated_decision: Decision | None = None
