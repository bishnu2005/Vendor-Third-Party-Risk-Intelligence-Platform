"""The single analysis pipeline used by the API and the demo seeder.

  risk records (MongoDB) -> extract_risk_signals (spaCy)
                         -> calculate_risk_score (deterministic, final)
                         -> generate_explanation (bounded LLM or deterministic template)
                         -> analysis_results document (immutable audit record)

The score, tier, mitigations and evidence are computed and fixed BEFORE the
explanation step, which receives copies of them and returns only text.
"""
from datetime import datetime, timezone
from typing import Any, Dict, List

from database import analysis_results_collection, risk_events_collection
from llm import generate_explanation
from nlp import EXTRACTOR_VERSION, extract_risk_signals
from scoring import calculate_category_breakdown, calculate_risk_score, scoring_snapshot


def extract_vendor_signals(events: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Run NLP over every record; each signal is traceable to its record and span."""
    signals: List[Dict[str, Any]] = []
    for evt in events:
        for signal in extract_risk_signals(evt.get("event_text", "")):
            signal["event_id"] = str(evt["_id"])
            signal["source"] = evt.get("source")
            signals.append(signal)
    return signals


def run_vendor_analysis(vendor: Dict[str, Any]) -> Dict[str, Any]:
    """Analyze one vendor document, persist the result and return it (with _id)."""
    vendor_id = str(vendor["_id"])
    events = list(risk_events_collection.find({"vendor_id": vendor_id}).sort([("date_reported", 1), ("_id", 1)]))

    signals = extract_vendor_signals(events)
    score, risk_tier, mitigation_areas = calculate_risk_score(signals)
    category_breakdown = calculate_category_breakdown(signals)

    # Read-only copies: nothing the explanation step does can reach the scored values.
    explanation = generate_explanation(
        vendor_name=vendor.get("name", ""),
        score=score,
        risk_tier=risk_tier,
        detected_signals=[dict(s) for s in signals],
        mitigation_areas=list(mitigation_areas),
    )

    doc = {
        "vendor_id": vendor_id,
        "score": score,
        "risk_tier": risk_tier,
        "mitigation_areas": mitigation_areas,
        "detected_signals": signals,
        "category_breakdown": category_breakdown,
        "events_analyzed": len(events),
        "scoring_snapshot": scoring_snapshot(),
        "extractor_version": EXTRACTOR_VERSION,
        "llm_explanation": explanation.explanation,
        "explanation_source": explanation.source,
        "llm_status": explanation.status,
        "llm_model": explanation.model,
        "llm_fallback_reason": explanation.fallback_reason,
        "analyzed_at": datetime.now(timezone.utc),
    }
    doc["_id"] = analysis_results_collection.insert_one(doc).inserted_id
    return doc
