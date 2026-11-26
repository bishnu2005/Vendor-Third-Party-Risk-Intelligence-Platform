"""Transparent, deterministic weighted risk scoring.

This module is the single source of truth for vendor risk scores and tiers.
No LLM output is ever read here: the score is a pure function of the NLP signals
and the constants below, so the same signals always give the same result.
"""
from typing import Any, Dict, List, Tuple

# Bump whenever weights, thresholds or mitigation mapping change. Stored with every
# analysis so historical scores stay explainable after the model evolves.
SCORING_VERSION = "1.0.0"

# Points added (once) when at least one signal of the category is detected.
RISK_WEIGHTS: Dict[str, float] = {
    "compliance": 40.0,
    "financial": 30.0,
    "operational": 20.0,
}

# Evaluated top-down; the first threshold the score meets sets the tier.
# The maximum attainable score is sum(RISK_WEIGHTS.values()) == 90.
TIER_THRESHOLDS: Dict[str, float] = {
    "Critical": 80.0,
    "High": 50.0,
    "Medium": 20.0,
    "Low": 0.0,
}

MITIGATION_ACTIONS: Dict[str, str] = {
    "compliance": "Initiate legal & regulatory audit.",
    "financial": "Request updated financial statements & credit check.",
    "operational": "Review incident response and business continuity plans.",
}


def calculate_category_breakdown(signals: List[Dict[str, Any]]) -> Dict[str, float]:
    """Points contributed by each detected category (each category counted once)."""
    detected = {s.get("category") for s in signals if s.get("category") in RISK_WEIGHTS}
    return {cat: RISK_WEIGHTS[cat] for cat in RISK_WEIGHTS if cat in detected}


def determine_tier(score: float) -> str:
    for tier, threshold in TIER_THRESHOLDS.items():
        if score >= threshold:
            return tier
    return "Low"


def calculate_risk_score(signals: List[Dict[str, Any]]) -> Tuple[float, str, List[str]]:
    """
    Deterministically calculates the vendor risk score, tier, and mitigation areas
    based strictly on detected NLP signals and predefined weights.

    Mitigation areas are prioritized by category weight (highest risk first), so
    the ordering is stable across runs and processes.
    """
    breakdown = calculate_category_breakdown(signals)
    score = float(sum(breakdown.values()))
    risk_tier = determine_tier(score)
    prioritized = sorted(breakdown, key=lambda cat: (-RISK_WEIGHTS[cat], cat))
    mitigation_areas = [MITIGATION_ACTIONS[cat] for cat in prioritized]
    return score, risk_tier, mitigation_areas


def scoring_snapshot() -> Dict[str, Any]:
    """The exact configuration that produced a score, persisted with each analysis."""
    return {
        "version": SCORING_VERSION,
        "weights": dict(RISK_WEIGHTS),
        "tier_thresholds": dict(TIER_THRESHOLDS),
        "max_score": float(sum(RISK_WEIGHTS.values())),
        "formula": "score = sum(weight[c] for c in distinct detected categories); "
                   "tier = first tier (Critical, High, Medium, Low) whose threshold <= score",
    }
