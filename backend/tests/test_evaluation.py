"""The precision/recall harness: dataset integrity, metric math, CLI/API agreement."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from evaluation import CATEGORIES, evaluate_records, load_dataset, run_nlp_evaluation, validate_dataset
from nlp import extract_risk_signals


@pytest.fixture(scope="module")
def dataset():
    return load_dataset()


@pytest.fixture(scope="module")
def result():
    return run_nlp_evaluation()


def test_dataset_is_labeled_synthetic_and_balanced(dataset):
    meta, records = dataset["metadata"], dataset["records"]
    assert meta["synthetic"] is True and "SYNTHETIC" in meta["description"]
    assert meta["composition"]["total"] == len(records) == 64
    assert len({r["id"] for r in records}) == len(records)
    clean = [r for r in records if not r["expected_categories"]]
    assert len(clean) == meta["composition"]["clean_controls"] == 16
    for c in CATEGORIES:
        positives = [r for r in records if c in r["expected_categories"]]
        assert len(positives) >= 15, c


def test_validate_dataset_rejects_bad_input():
    with pytest.raises(ValueError):
        validate_dataset({"records": []})
    with pytest.raises(ValueError):
        validate_dataset({"records": [{"id": "a", "text": "x", "expected_categories": ["reputational"]}]})
    with pytest.raises(ValueError):
        validate_dataset({"records": [{"id": "a", "text": "x"}, {"id": "a", "text": "y"}]})


def test_metrics_match_independent_recount(dataset, result):
    tp = fp = fn = 0
    for r in dataset["records"]:
        exp = set(r["expected_categories"])
        got = {s["category"] for s in extract_risk_signals(r["text"])}
        tp, fp, fn = tp + len(exp & got), fp + len(got - exp), fn + len(exp - got)
    assert (result["true_positives"], result["false_positives"], result["false_negatives"]) == (tp, fp, fn)
    p, r_ = tp / (tp + fp), tp / (tp + fn)
    assert result["precision"] == round(p, 4)
    assert result["recall"] == round(r_, 4)
    assert result["f1_score"] == round(2 * p * r_ / (p + r_), 4)


def test_micro_macro_and_per_category_consistency(result):
    per = result["per_category"]
    for key in ("true_positives", "false_positives", "false_negatives"):
        assert sum(per[c][key] for c in CATEGORIES) == result["micro"][key]
    for m in ("precision", "recall", "f1_score"):
        assert result["macro"][m] == round(sum(per[c][m] for c in CATEGORIES) / 3, 4)
    for c in CATEGORIES:
        v = per[c]
        assert v["true_positives"] + v["false_negatives"] == v["support"]
        assert v["true_positives"] + v["false_positives"] + v["false_negatives"] + v["true_negatives"] == 64


def test_error_cases_are_complete(result, dataset):
    rl = result["record_level"]
    assert len(result["errors"]) == rl["records"] - round(rl["exact_match_accuracy"] * rl["records"])
    fp = sum(len(e["false_positive_categories"]) for e in result["errors"])
    fn = sum(len(e["false_negative_categories"]) for e in result["errors"])
    assert (fp, fn) == (result["false_positives"], result["false_negatives"])
    clean_ids = {r["id"] for r in dataset["records"] if not r["expected_categories"]}
    assert rl["clean_controls_with_false_alarm"] == len([e for e in result["errors"] if e["id"] in clean_ids])


def test_evaluate_records_on_tiny_known_set():
    records = [
        {"id": "1", "text": "A regulatory lawsuit was filed.", "expected_categories": ["compliance"]},
        {"id": "2", "text": "Shipments arrived on schedule.", "expected_categories": []},
        {"id": "3", "text": "The firm went into administration.", "expected_categories": ["financial"]},
    ]
    r = evaluate_records(records)
    assert r["micro"] == {"true_positives": 1, "false_positives": 0, "false_negatives": 1,
                          "precision": 1.0, "recall": 0.5, "f1_score": 0.6667}
    assert r["record_level"]["exact_match_accuracy"] == round(2 / 3, 4)
    assert [e["id"] for e in r["errors"]] == ["3"]


def test_cli_script_runs_and_matches_api(client, tmp_path, result):
    script = Path("/eval/run_evaluation.py")
    if not script.is_file():
        script = Path(__file__).resolve().parents[2] / "eval" / "run_evaluation.py"
    out = tmp_path / "results.json"
    proc = subprocess.run([sys.executable, str(script), "--out", str(out), "--no-errors"],
                          capture_output=True, text=True, check=True)
    assert "micro-avg" in proc.stdout and "SYNTHETIC" in proc.stdout
    written = json.loads(out.read_text())
    api = client.get("/analytics/evaluation").json()
    for key in ("micro", "macro", "per_category", "record_level"):
        assert written[key] == api[key] == result[key]
    assert api["dataset_type"] == "synthetic" and api["dataset_size"] == 64
