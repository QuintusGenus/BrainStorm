"""Fake provider for dry-run / testing without real API keys."""

from __future__ import annotations

import json

from .base import Provider

_CANNED_EVALUATION = {
    "idea": "AI-powered pet food subscription",
    "one_liner": "Personalized nutrition plans for pets using AI analysis of health data.",
    "target_user": "Pet owners aged 25-45 who care about pet health and convenience.",
    "assumptions": [
        "Pet owners are willing to pay a premium for personalized nutrition",
        "AI can meaningfully improve pet diet recommendations",
        "Subscription model reduces churn vs one-time purchase",
    ],
    "killer_risks": [
        {"risk": "Regulatory scrutiny on pet food health claims", "test": "Consult with pet food regulatory expert within 48h"},
        {"risk": "High customer acquisition cost in crowded pet market", "test": "Run $500 Facebook ad test targeting pet owners"},
    ],
    "mvp": "Landing page + quiz that generates a sample meal plan, manual fulfillment for first 50 customers.",
    "channels": ["Instagram pet influencers", "Vet clinic partnerships", "Facebook pet groups"],
    "metrics": ["CAC", "30-day retention", "NPS", "Average order value"],
    "score": {"pain": 7, "distribution": 6, "mvp_speed": 8, "defensibility": 5, "reg_risk_inverse": 6},
    "notes": "Strong emotional appeal. Main risk is differentiation from existing players like Ollie and Farmer's Dog.",
}

_CANNED_DECISION = {
    "winner_idea": "AI-powered pet food subscription",
    "why": [
        "High emotional resonance with target market",
        "Clear MVP path with manual fulfillment",
        "Strong unit economics potential at scale",
    ],
    "scope_not": [
        "International expansion",
        "Cat food (dogs only for MVP)",
        "Custom manufacturing (use white-label initially)",
    ],
    "two_week_plan": [
        {
            "task": "Build landing page with quiz funnel",
            "priority": "P0",
            "owner_agent": "VentureBuilder",
            "acceptance_criteria": "Page live, quiz completes, email captured",
            "estimate_hours": 16,
            "dependencies": [],
        },
        {
            "task": "Set up ad campaigns on Instagram and Facebook",
            "priority": "P0",
            "owner_agent": "Growth",
            "acceptance_criteria": "Campaigns live with $500 budget, tracking pixels installed",
            "estimate_hours": 8,
            "dependencies": ["Build landing page with quiz funnel"],
        },
        {
            "task": "Source white-label pet food supplier",
            "priority": "P1",
            "owner_agent": "VentureBuilder",
            "acceptance_criteria": "LOI signed with at least one supplier",
            "estimate_hours": 12,
            "dependencies": [],
        },
        {
            "task": "Regulatory compliance review",
            "priority": "P1",
            "owner_agent": "Skeptic",
            "acceptance_criteria": "Written summary of FDA/state requirements for pet food claims",
            "estimate_hours": 6,
            "dependencies": [],
        },
        {
            "task": "Design AI nutrition algorithm v0",
            "priority": "P2",
            "owner_agent": "VentureBuilder",
            "acceptance_criteria": "Rule-based system mapping breed/age/weight to meal plans",
            "estimate_hours": 20,
            "dependencies": ["Regulatory compliance review"],
        },
    ],
    "next_48h_tests": [
        "Launch smoke-test landing page and measure signup conversion",
        "Post in 3 pet Facebook groups to gauge organic interest",
        "Call 5 local vets to test partnership willingness",
    ],
    "risk_register": [
        {
            "risk": "Low landing page conversion",
            "impact": "high",
            "likelihood": "medium",
            "mitigation": "A/B test headlines and value props",
            "stop_condition": "Conversion below 2% after 1000 visitors",
        },
        {
            "risk": "Supplier quality issues",
            "impact": "high",
            "likelihood": "low",
            "mitigation": "Order samples from 3 suppliers before committing",
            "stop_condition": "No supplier meets quality bar after 2 weeks",
        },
    ],
}

# Variant decisions so ensemble dry-run produces distinct votes from each provider.
_CANNED_DECISION_B = {
    "winner_idea": "AI-powered pet food subscription",
    "why": [
        "Large and growing pet care TAM",
        "Clear MVP path with manual fulfillment",
        "Recurring revenue model with high retention potential",
    ],
    "scope_not": [
        "International expansion",
        "Exotic pets (dogs and cats only)",
        "Building own manufacturing facility",
    ],
    "two_week_plan": [
        {
            "task": "Build landing page with quiz funnel",
            "priority": "P0",
            "owner_agent": "VentureBuilder",
            "acceptance_criteria": "Page live, quiz completes, email captured",
            "estimate_hours": 14,
            "dependencies": [],
        },
        {
            "task": "Conduct 20 customer discovery interviews",
            "priority": "P0",
            "owner_agent": "Skeptic",
            "acceptance_criteria": "20 interviews completed, insights documented",
            "estimate_hours": 10,
            "dependencies": [],
        },
        {
            "task": "Set up ad campaigns on Instagram and Facebook",
            "priority": "P1",
            "owner_agent": "Growth",
            "acceptance_criteria": "Campaigns live with $300 budget, tracking installed",
            "estimate_hours": 6,
            "dependencies": ["Build landing page with quiz funnel"],
        },
    ],
    "next_48h_tests": [
        "Post in 3 pet Facebook groups to gauge organic interest",
        "Survey 10 dog owners on willingness to pay for AI nutrition",
    ],
    "risk_register": [
        {
            "risk": "Low landing page conversion",
            "impact": "medium",
            "likelihood": "high",
            "mitigation": "Run 3 headline variants simultaneously",
            "stop_condition": "Below 1.5% conversion after 500 visitors",
        },
        {
            "risk": "Weak differentiation from incumbents",
            "impact": "high",
            "likelihood": "medium",
            "mitigation": "Lead with AI personalization angle in all messaging",
            "stop_condition": "NPS below 30 after first 50 customers",
        },
    ],
}

_CANNED_DECISION_C = {
    "winner_idea": "AI-powered pet food subscription",
    "why": [
        "High emotional resonance with target market",
        "Subscription model has proven LTV in pet vertical",
        "AI angle provides defensible differentiation",
    ],
    "scope_not": [
        "Cat food (dogs only for MVP)",
        "International expansion",
        "Brick-and-mortar retail",
    ],
    "two_week_plan": [
        {
            "task": "Build landing page with quiz funnel",
            "priority": "P0",
            "owner_agent": "VentureBuilder",
            "acceptance_criteria": "Landing page live with email capture",
            "estimate_hours": 12,
            "dependencies": [],
        },
        {
            "task": "Source white-label pet food supplier",
            "priority": "P0",
            "owner_agent": "VentureBuilder",
            "acceptance_criteria": "Samples ordered from 3 suppliers",
            "estimate_hours": 10,
            "dependencies": [],
        },
        {
            "task": "Partner outreach to 10 pet influencers",
            "priority": "P1",
            "owner_agent": "Growth",
            "acceptance_criteria": "3 influencers agree to trial partnership",
            "estimate_hours": 8,
            "dependencies": ["Build landing page with quiz funnel"],
        },
        {
            "task": "Regulatory compliance review",
            "priority": "P1",
            "owner_agent": "Skeptic",
            "acceptance_criteria": "Compliance checklist created and reviewed",
            "estimate_hours": 5,
            "dependencies": [],
        },
    ],
    "next_48h_tests": [
        "Launch smoke-test landing page and measure signup conversion",
        "DM 5 mid-tier pet influencers to test partnership interest",
        "Call 5 local vets to test partnership willingness",
    ],
    "risk_register": [
        {
            "risk": "Low landing page conversion",
            "impact": "high",
            "likelihood": "medium",
            "mitigation": "A/B test headlines and value props",
            "stop_condition": "Conversion below 2% after 1000 visitors",
        },
        {
            "risk": "Supplier quality issues",
            "impact": "high",
            "likelihood": "low",
            "mitigation": "Taste-test samples with 10 dogs before committing",
            "stop_condition": "No supplier meets quality bar after 2 weeks",
        },
    ],
}

_CANNED_CRITIQUE = {
    "idea": "AI-powered pet food subscription",
    "one_liner": "Personalized nutrition plans for pets using AI — refined after peer critique to emphasize data-driven differentiation.",
    "target_user": "Health-conscious pet owners aged 28-42 in urban areas with disposable income (confirmed across evaluations).",
    "assumptions": [
        "Pet owners are willing to pay 20-30% premium for AI-personalized nutrition (narrowed after critique)",
        "AI recommendations can demonstrably improve pet health metrics within 90 days",
        "Subscription model reduces churn vs one-time purchase — supported by competitor data",
    ],
    "killer_risks": [
        {"risk": "Regulatory scrutiny on pet food health claims", "test": "Consult pet food regulatory expert + review FDA guidance within 48h"},
        {"risk": "High CAC in crowded market — peers flagged saturation risk", "test": "Run $500 multi-channel ad test comparing 3 positioning angles"},
        {"risk": "AI differentiation perceived as gimmick", "test": "A/B test AI-branded vs non-AI-branded landing pages"},
    ],
    "mvp": "Landing page + quiz generating personalized meal plan + manual fulfillment for first 50 dogs. Add vet endorsement badge (raised by peer review).",
    "channels": ["Instagram pet influencers", "Vet clinic partnerships (emphasized by peers)", "Facebook pet groups", "Dog park sampling events"],
    "metrics": ["CAC by channel", "30-day retention", "NPS", "Average order value", "Referral rate (added after peer input)"],
    "score": {"pain": 7, "distribution": 6, "mvp_speed": 8, "defensibility": 5, "reg_risk_inverse": 5},
    "notes": "After cross-critique: main consensus is strong emotional appeal but differentiation risk is higher than initially assessed. Vet partnerships surfaced as strongest channel across all evaluations. Regulatory risk slightly elevated after peer scrutiny.",
}

_DECISION_VARIANTS = [_CANNED_DECISION, _CANNED_DECISION_B, _CANNED_DECISION_C]


class FakeProvider(Provider):
    """Returns canned JSON responses for pipeline testing without API keys."""

    name = "fake"
    _judge_call_count: int = 0

    def generate(self, system: str, user: str, *, model: str | None = None, temperature: float = 0.7) -> str:
        if "winner_idea" in system or "Judge" in system:
            variant = _DECISION_VARIANTS[self._judge_call_count % len(_DECISION_VARIANTS)]
            FakeProvider._judge_call_count += 1
            return json.dumps(variant)
        if "cross-critique" in system.lower():
            return json.dumps(_CANNED_CRITIQUE)
        return json.dumps(_CANNED_EVALUATION)
