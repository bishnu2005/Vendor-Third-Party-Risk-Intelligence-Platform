def test_summary_empty(client):
    body = client.get("/analytics/summary").json()
    assert body["total_analyzed"] == 0 and body["average_score"] == 0.0
    assert body["tier_distribution"] == {"Low": 0, "Medium": 0, "High": 0, "Critical": 0}
    assert body["signal_frequency"] == {"compliance": 0, "financial": 0, "operational": 0}


def test_summary_uses_latest_analysis_per_vendor(client, make_vendor, add_event):
    a = make_vendor(name="A")
    add_event(a["id"], "An outage occurred.")
    client.post(f"/vendors/{a['id']}/analyze")                      # A: 20 Medium (superseded)
    add_event(a["id"], "A regulatory lawsuit and revenue loss.")
    client.post(f"/vendors/{a['id']}/analyze")                      # A: 90 Critical (latest)

    b = make_vendor(name="B")
    add_event(b["id"], "Debt keeps rising.")
    client.post(f"/vendors/{b['id']}/analyze")                      # B: 30 Medium

    c = make_vendor(name="C")
    client.post(f"/vendors/{c['id']}/analyze")                      # C: 0 Low

    body = client.get("/analytics/summary").json()
    assert body["total_analyzed"] == 3
    assert body["total_analyses"] == 4
    assert body["average_score"] == round((90 + 30 + 0) / 3, 2)
    assert body["tier_distribution"] == {"Low": 1, "Medium": 1, "High": 0, "Critical": 1}
    assert body["signal_frequency"] == {"compliance": 1, "financial": 2, "operational": 1}
    assert body["keyword_frequency"]["outage"] == 1
    assert sum(body["keyword_frequency"].values()) == 4


def test_summary_excludes_deleted_vendors(client, make_vendor, add_event):
    v = make_vendor()
    add_event(v["id"], "An outage occurred.")
    client.post(f"/vendors/{v['id']}/analyze")
    client.delete(f"/vendors/{v['id']}")
    assert client.get("/analytics/summary").json()["total_analyzed"] == 0


def test_scoring_config_is_published(client):
    body = client.get("/scoring/config").json()
    assert body["weights"] == {"compliance": 40.0, "financial": 30.0, "operational": 20.0}
    assert body["max_score"] == 90.0
    assert body["version"] and "score = sum" in body["formula"]


def test_summary_tolerates_legacy_docs_and_ignores_orphans(client, make_vendor):
    """Regression: older analysis documents (no keyword_matched, unknown vendor_id) must not 500."""
    from datetime import datetime, timezone

    import database

    v = make_vendor()
    now = datetime.now(timezone.utc)
    database.analysis_results_collection.insert_many([
        {"vendor_id": v["id"], "score": 60, "risk_tier": "High", "mitigation_areas": [],
         "detected_signals": [{"category": "compliance"}, {"category": "operational"}], "analyzed_at": now},
        {"vendor_id": "v1", "score": 90, "risk_tier": "Critical", "detected_signals": [], "analyzed_at": now},
    ])
    res = client.get("/analytics/summary")
    assert res.status_code == 200
    body = res.json()
    assert body["total_analyzed"] == 1 and body["average_score"] == 60.0
    assert body["tier_distribution"]["Critical"] == 0
    assert body["signal_frequency"] == {"compliance": 1, "financial": 0, "operational": 1}
    assert body["keyword_frequency"] == {}

    history = client.get(f"/vendors/{v['id']}/analyses")
    assert history.status_code == 200
    assert history.json()[0]["detected_signals"][0]["keyword_matched"] == ""
