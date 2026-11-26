from models import MAX_EVENT_TEXT_LEN


def test_ingest_and_list_risk_events(client, make_vendor, add_event):
    v = make_vendor()
    e1 = add_event(v["id"], "Regulators issued a penalty.", source="News", category="compliance")
    e2 = add_event(v["id"], "Quarterly revenue fell sharply.", source="Filing")
    assert e1["vendor_id"] == v["id"] and e1["category"] == "compliance"
    assert e2["category"] is None

    listed = client.get(f"/vendors/{v['id']}/risk-events").json()
    assert [e["id"] for e in listed] == [e1["id"], e2["id"]]
    assert listed[0]["event_text"] == "Regulators issued a penalty."


def test_events_are_scoped_to_vendor(client, make_vendor, add_event):
    a, b = make_vendor(name="A"), make_vendor(name="B")
    add_event(a["id"], "An outage occurred.")
    assert client.get(f"/vendors/{b['id']}/risk-events").json() == []


def test_risk_event_validation(client, make_vendor):
    v = make_vendor()
    url = f"/vendors/{v['id']}/risk-events"
    assert client.post(url, json={"source": "x"}).status_code == 422
    assert client.post(url, json={"source": "", "event_text": "t"}).status_code == 422
    assert client.post(url, json={"source": "x", "event_text": "t" * (MAX_EVENT_TEXT_LEN + 1)}).status_code == 422
    assert client.post(url, json={"source": "x", "event_text": "t", "category": "reputational"}).status_code == 422
    assert client.post(url, json={"source": "x", "event_text": "t", "vendor_id": "spoof"}).status_code == 422


def test_risk_event_for_missing_vendor(client):
    res = client.post("/vendors/65a000000000000000000000/risk-events", json={"source": "x", "event_text": "y"})
    assert res.status_code == 404
