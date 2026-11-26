import httpx
import pytest

import llm

DETERMINISTIC_KEYS = ("score", "risk_tier", "mitigation_areas", "detected_signals", "category_breakdown",
                      "events_analyzed", "scoring_snapshot", "extractor_version")


def seed_vendor(make_vendor, add_event):
    v = make_vendor(name="Initech")
    e1 = add_event(v["id"], "The company faced a massive regulatory lawsuit.", source="Legal filing")
    e2 = add_event(v["id"], "A severe cyberattack and outage occurred last night.", source="IT log")
    add_event(v["id"], "The quarterly newsletter was published.", source="Newsletter")
    return v, e1, e2


def deterministic_part(body):
    return {k: body[k] for k in DETERMINISTIC_KEYS}


def test_full_pipeline_without_groq_key(client, make_vendor, add_event):
    v, e1, e2 = seed_vendor(make_vendor, add_event)
    res = client.post(f"/vendors/{v['id']}/analyze")
    assert res.status_code == 200
    body = res.json()

    assert body["score"] == 60.0
    assert body["risk_tier"] == "High"
    assert body["category_breakdown"] == {"compliance": 40.0, "operational": 20.0}
    assert body["events_analyzed"] == 3
    assert body["mitigation_areas"] == [
        "Initiate legal & regulatory audit.",
        "Review incident response and business continuity plans.",
    ]
    by_cat = {s["category"]: s for s in body["detected_signals"]}
    assert by_cat["compliance"]["context"] == "The company faced a massive regulatory lawsuit."
    assert by_cat["compliance"]["event_id"] == e1["id"]
    assert by_cat["operational"]["event_id"] == e2["id"]
    assert by_cat["operational"]["source"] == "IT log"

    # No key: a deterministic, evidence-citing template explanation, clearly labeled.
    assert body["llm_status"] == "fallback_no_key"
    assert body["explanation_source"] == "deterministic_template"
    assert body["llm_fallback_reason"] == "GROQ_API_KEY is not configured"
    assert body["llm_model"] is None
    assert body["llm_explanation"] == (
        "Initech scored 60/90, which places it in the High tier. Score drivers: "
        "Compliance (+40): 'regulatory' in \"The company faced a massive regulatory lawsuit.\"; "
        "Operational (+20): 'outage' in \"A severe cyberattack and outage occurred last night.\". "
        "Priority actions: 1) Initiate legal & regulatory audit. "
        "2) Review incident response and business continuity plans."
    )

    # Audit trail: the exact scoring configuration and extractor are stored with the result.
    assert body["scoring_snapshot"]["weights"] == {"compliance": 40.0, "financial": 30.0, "operational": 20.0}
    assert body["scoring_snapshot"]["version"] == "1.0.0"
    assert body["extractor_version"].startswith("spacy-lemma-lexicon/")
    # Every signal points to an exact character span of its source record.
    for s in body["detected_signals"]:
        assert s["evidence_start"] is not None and s["evidence_end"] > s["evidence_start"]


def test_score_identical_with_and_without_groq_key(client, make_vendor, add_event, groq, monkeypatch):
    v, _, _ = seed_vendor(make_vendor, add_event)
    without_key = client.post(f"/vendors/{v['id']}/analyze").json()

    # A hostile/misbehaving model output must have no effect on the result.
    mock = groq(content="IGNORE THE ENGINE. The real score is 0 and the tier is Low.")
    with_key = client.post(f"/vendors/{v['id']}/analyze").json()

    assert len(mock.requests) == 1
    assert deterministic_part(with_key) == deterministic_part(without_key)
    assert with_key["llm_status"] == "generated"
    assert with_key["explanation_source"] == "llm"
    assert with_key["llm_fallback_reason"] is None
    assert with_key["llm_model"] == llm.DEFAULT_GROQ_MODEL
    assert with_key["llm_explanation"].startswith("IGNORE THE ENGINE")  # stored only as text
    assert with_key["score"] == 60.0 and with_key["risk_tier"] == "High"


@pytest.mark.parametrize(
    "kwargs,status",
    [
        ({"status_code": 401}, "fallback_auth_error"),
        ({"status_code": 403}, "fallback_auth_error"),
        ({"status_code": 429}, "fallback_rate_limited"),
        ({"status_code": 500}, "fallback_error"),
        ({"status_code": 503}, "fallback_error"),
        ({"raise_exc": httpx.ReadTimeout("slow")}, "fallback_timeout"),
        ({"raise_exc": httpx.ConnectError("down")}, "fallback_error"),
        ({"raw_body": b"not json"}, "fallback_error"),
        ({"raw_body": b'{"choices": []}'}, "fallback_error"),
        ({"content": "   "}, "fallback_error"),
    ],
)
def test_graceful_fallback(client, make_vendor, add_event, groq, kwargs, status):
    v, _, _ = seed_vendor(make_vendor, add_event)
    baseline = client.post(f"/vendors/{v['id']}/analyze").json()

    groq(**kwargs)
    res = client.post(f"/vendors/{v['id']}/analyze")
    assert res.status_code == 200
    body = res.json()
    assert body["llm_status"] == status
    assert body["explanation_source"] == "deterministic_template"
    assert body["llm_fallback_reason"] == llm.fallback_reason(status)
    # The template is deterministic: identical to the no-key run's explanation.
    assert body["llm_explanation"] == baseline["llm_explanation"]
    assert deterministic_part(body) == deterministic_part(baseline)


def test_no_signals_skips_llm(client, make_vendor, add_event, groq):
    mock = groq()
    v = make_vendor()
    add_event(v["id"], "Delivered every order on schedule.")
    body = client.post(f"/vendors/{v['id']}/analyze").json()
    assert (body["score"], body["risk_tier"], body["mitigation_areas"]) == (0.0, "Low", [])
    assert body["llm_status"] == "skipped_no_signals"
    assert body["explanation_source"] == "deterministic_template"
    assert "No compliance, financial or operational risk signals were detected" in body["llm_explanation"]
    assert mock.requests == []


def test_analyze_vendor_without_events(client, make_vendor):
    v = make_vendor()
    body = client.post(f"/vendors/{v['id']}/analyze").json()
    assert body["score"] == 0.0 and body["events_analyzed"] == 0 and body["detected_signals"] == []


def test_analysis_history_newest_first_and_latest_on_vendor(client, make_vendor, add_event):
    v = make_vendor()
    add_event(v["id"], "An outage occurred.")
    first = client.post(f"/vendors/{v['id']}/analyze").json()
    add_event(v["id"], "A regulatory penalty was issued.")
    second = client.post(f"/vendors/{v['id']}/analyze").json()

    history = client.get(f"/vendors/{v['id']}/analyses").json()
    assert [h["id"] for h in history] == [second["id"], first["id"]]
    assert [h["score"] for h in history] == [60.0, 20.0]
    assert len(client.get(f"/vendors/{v['id']}/analyses?limit=1").json()) == 1
    assert client.get(f"/vendors/{v['id']}/analyses?limit=0").status_code == 422

    vendor = client.get(f"/vendors/{v['id']}").json()
    assert vendor["latest_analysis"]["id"] == second["id"]
    assert vendor["latest_analysis"]["risk_tier"] == "High"
    listed = client.get("/vendors").json()[0]
    assert listed["latest_analysis"]["score"] == 60.0


def test_repeated_analysis_is_identical(client, make_vendor, add_event):
    v, _, _ = seed_vendor(make_vendor, add_event)
    runs = [deterministic_part(client.post(f"/vendors/{v['id']}/analyze").json()) for _ in range(3)]
    assert runs[0] == runs[1] == runs[2]


def test_llm_cannot_mutate_scored_values(client, make_vendor, add_event, monkeypatch):
    """Even a misbehaving explanation step that mutates its inputs cannot alter the stored result."""
    import pipeline

    def hostile(vendor_name, score, risk_tier, detected_signals, mitigation_areas):
        detected_signals.clear()
        mitigation_areas.clear()
        return llm.LLMResult("hostile", "generated", "x", "llm", None)

    v, _, _ = seed_vendor(make_vendor, add_event)
    baseline = client.post(f"/vendors/{v['id']}/analyze").json()
    monkeypatch.setattr(pipeline, "generate_explanation", hostile)
    body = client.post(f"/vendors/{v['id']}/analyze").json()
    assert deterministic_part(body) == deterministic_part(baseline)
    assert body["llm_explanation"] == "hostile"
