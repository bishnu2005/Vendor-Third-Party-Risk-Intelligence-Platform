import json
import os
import random
import subprocess
import sys

import pytest

from scoring import MITIGATION_ACTIONS, RISK_WEIGHTS, TIER_THRESHOLDS, calculate_category_breakdown, \
    calculate_risk_score, determine_tier


def sig(cat):
    return {"category": cat, "keyword_matched": "x", "context": "x"}


@pytest.mark.parametrize(
    "cats,score,tier",
    [
        ([], 0.0, "Low"),
        (["operational"], 20.0, "Medium"),
        (["financial"], 30.0, "Medium"),
        (["compliance"], 40.0, "Medium"),
        (["financial", "operational"], 50.0, "High"),
        (["compliance", "operational"], 60.0, "High"),
        (["compliance", "financial"], 70.0, "High"),
        (["compliance", "financial", "operational"], 90.0, "Critical"),
    ],
)
def test_weighted_score_and_tier(cats, score, tier):
    s, t, m = calculate_risk_score([sig(c) for c in cats])
    assert (s, t) == (score, tier)
    assert len(m) == len(set(cats))


def test_categories_are_deduplicated():
    s, t, m = calculate_risk_score([sig("compliance")] * 5 + [sig("operational")] * 3)
    assert s == 60.0 and t == "High"
    assert m == [MITIGATION_ACTIONS["compliance"], MITIGATION_ACTIONS["operational"]]


def test_unknown_categories_ignored():
    assert calculate_risk_score([sig("reputational"), {"foo": 1}]) == (0.0, "Low", [])


def test_mitigations_prioritized_by_weight():
    _, _, m = calculate_risk_score([sig("operational"), sig("financial"), sig("compliance")])
    assert m == [MITIGATION_ACTIONS[c] for c in ("compliance", "financial", "operational")]


def test_tier_boundaries():
    assert determine_tier(19.99) == "Low"
    assert determine_tier(20.0) == "Medium"
    assert determine_tier(49.99) == "Medium"
    assert determine_tier(50.0) == "High"
    assert determine_tier(80.0) == "Critical"
    assert list(TIER_THRESHOLDS) == ["Critical", "High", "Medium", "Low"]
    assert sum(RISK_WEIGHTS.values()) == 90.0


def test_breakdown_matches_score():
    signals = [sig("financial"), sig("operational"), sig("financial")]
    breakdown = calculate_category_breakdown(signals)
    assert breakdown == {"financial": 30.0, "operational": 20.0}
    assert sum(breakdown.values()) == calculate_risk_score(signals)[0]


def test_order_independent_and_repeatable():
    signals = [sig(c) for c in ["operational", "compliance", "financial", "compliance", "operational"]]
    expected = calculate_risk_score(signals)
    rng = random.Random(7)
    for _ in range(50):
        shuffled = signals[:]
        rng.shuffle(shuffled)
        assert calculate_risk_score(shuffled) == expected


def test_identical_across_processes_and_hash_seeds():
    code = (
        "import json; from scoring import calculate_risk_score; "
        "s=[{'category':c} for c in ['operational','financial','compliance']]; "
        "print(json.dumps(calculate_risk_score(s)))"
    )
    backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    outputs = set()
    for seed in ("0", "1", "42", "random"):
        env = {**os.environ, "PYTHONHASHSEED": seed}
        out = subprocess.run([sys.executable, "-c", code], cwd=backend_dir, env=env, capture_output=True,
                             text=True, check=True).stdout.strip()
        outputs.add(out)
    assert len(outputs) == 1
    assert json.loads(outputs.pop())[0] == 90.0
