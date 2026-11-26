"""Precision/recall evaluation of the NLP risk-signal extractor.

Ground truth lives in eval/labeled_vendor_records.json: a SYNTHETIC, hand-labeled,
multi-label benchmark (see its metadata). This module is the single implementation
used by both GET /analytics/evaluation and eval/run_evaluation.py, so the API and
the CLI always report identical numbers.

Metrics are computed per category (each record is a positive or negative example
for each category), then micro-averaged (pooled TP/FP/FN) and macro-averaged
(unweighted mean of per-category scores). Record-level exact-match accuracy and the
false-alarm rate on clean control records are reported too, along with every error
case so mistakes can be inspected rather than only counted.
"""
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

from nlp import EXTRACTOR_VERSION, RISK_LEXICON, extract_risk_signals

DATASET_FILENAME = "labeled_vendor_records.json"
CATEGORIES: List[str] = list(RISK_LEXICON)


def _dataset_candidates() -> List[Path]:
    here = Path(__file__).resolve().parent
    paths = []
    if os.getenv("EVAL_DATASET_PATH"):
        paths.append(Path(os.environ["EVAL_DATASET_PATH"]))
    paths.append(here.parent / "eval" / DATASET_FILENAME)  # repository checkout
    paths.append(Path("/eval") / DATASET_FILENAME)          # Docker image / compose mount
    return paths


def load_dataset(path: Optional[str] = None) -> Dict[str, Any]:
    candidates = [Path(path)] if path else _dataset_candidates()
    for candidate in candidates:
        if candidate.is_file():
            with candidate.open(encoding="utf-8") as fh:
                data = json.load(fh)
            validate_dataset(data)
            return data
    raise FileNotFoundError(f"Evaluation dataset not found; looked in: {', '.join(map(str, candidates))}")


def validate_dataset(data: Dict[str, Any]) -> None:
    records = data.get("records")
    if not isinstance(records, list) or not records:
        raise ValueError("Dataset must contain a non-empty 'records' list")
    seen = set()
    for r in records:
        if r.get("id") in seen:
            raise ValueError(f"Duplicate record id: {r.get('id')}")
        seen.add(r.get("id"))
        if not isinstance(r.get("text"), str) or not r["text"].strip():
            raise ValueError(f"Record {r.get('id')} has no text")
        unknown = set(r.get("expected_categories", [])) - set(CATEGORIES)
        if unknown:
            raise ValueError(f"Record {r.get('id')} has unknown categories: {sorted(unknown)}")


def _prf(tp: int, fp: int, fn: int) -> Dict[str, float]:
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
    return {"precision": round(precision, 4), "recall": round(recall, 4), "f1_score": round(f1, 4)}


def evaluate_records(records: List[Dict[str, Any]]) -> Dict[str, Any]:
    counts = {c: {"tp": 0, "fp": 0, "fn": 0, "tn": 0, "support": 0} for c in CATEGORIES}
    errors: List[Dict[str, Any]] = []
    exact_matches = 0
    clean_total = clean_false_alarms = 0

    for r in records:
        expected = set(r.get("expected_categories", []))
        signals = extract_risk_signals(r["text"])
        predicted = {s["category"] for s in signals}

        for c in CATEGORIES:
            counts[c]["support"] += c in expected
            if c in expected and c in predicted:
                counts[c]["tp"] += 1
            elif c in predicted:
                counts[c]["fp"] += 1
            elif c in expected:
                counts[c]["fn"] += 1
            else:
                counts[c]["tn"] += 1

        exact_matches += expected == predicted
        if not expected:
            clean_total += 1
            clean_false_alarms += bool(predicted)
        if expected != predicted:
            errors.append({
                "id": r.get("id"),
                "text": r["text"],
                "expected": sorted(expected),
                "predicted": sorted(predicted),
                "false_positive_categories": sorted(predicted - expected),
                "false_negative_categories": sorted(expected - predicted),
                "matched_keywords": {s["category"]: s["keyword_matched"] for s in signals},
                "note": r.get("note"),
            })

    per_category = {
        c: {"true_positives": v["tp"], "false_positives": v["fp"], "false_negatives": v["fn"],
            "true_negatives": v["tn"], "support": v["support"], **_prf(v["tp"], v["fp"], v["fn"])}
        for c, v in counts.items()
    }
    tp = sum(v["tp"] for v in counts.values())
    fp = sum(v["fp"] for v in counts.values())
    fn = sum(v["fn"] for v in counts.values())
    micro = {"true_positives": tp, "false_positives": fp, "false_negatives": fn, **_prf(tp, fp, fn)}
    macro = {m: round(sum(per_category[c][m] for c in CATEGORIES) / len(CATEGORIES), 4)
             for m in ("precision", "recall", "f1_score")}

    return {
        "micro": micro,
        "macro": macro,
        "per_category": per_category,
        "record_level": {
            "records": len(records),
            "exact_match_accuracy": round(exact_matches / len(records), 4) if records else 0.0,
            "clean_controls": clean_total,
            "clean_controls_with_false_alarm": clean_false_alarms,
            "clean_false_alarm_rate": round(clean_false_alarms / clean_total, 4) if clean_total else 0.0,
        },
        "errors": errors,
    }


def run_nlp_evaluation(path: Optional[str] = None) -> Dict[str, Any]:
    """Run the real extractor over the labeled benchmark. Top-level TP/FP/FN and
    precision/recall/F1 are the micro-averaged values."""
    data = load_dataset(path)
    meta = data.get("metadata", {})
    result = evaluate_records(data["records"])
    micro = result["micro"]
    return {
        **micro,
        **result,
        "dataset_name": meta.get("name"),
        "dataset_version": meta.get("version"),
        "dataset_size": len(data["records"]),
        "dataset_type": "synthetic" if meta.get("synthetic", True) else "real",
        "dataset_label": (
            "Synthetic benchmark: hand-labeled records written to resemble vendor risk sources. "
            "Used only to measure extraction effectiveness. Not vendor data."
        ),
        "extractor_version": EXTRACTOR_VERSION,
    }
