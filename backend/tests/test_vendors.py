from bson import ObjectId

from models import MAX_NAME_LEN, MAX_PROFILE_FIELDS


def test_create_and_get_vendor_with_heterogeneous_profile(client, make_vendor):
    profile = {"annual_revenue_usd": 1250000, "soc2_certified": True, "tier": "critical-supplier", "rating": 4.5}
    v = make_vendor(name="Globex", profile_data=profile)
    assert v["profile_data"] == profile
    assert v["latest_analysis"] is None
    assert v["created_at"].endswith("+00:00") or v["created_at"].endswith("Z")

    res = client.get(f"/vendors/{v['id']}")
    assert res.status_code == 200
    assert res.json()["name"] == "Globex"
    assert res.json()["profile_data"] == profile


def test_list_vendors_newest_first(client, make_vendor):
    a = make_vendor(name="First")
    b = make_vendor(name="Second")
    ids = [v["id"] for v in client.get("/vendors").json()]
    assert ids == [b["id"], a["id"]]


def test_update_vendor_partial(client, make_vendor):
    v = make_vendor()
    res = client.put(f"/vendors/{v['id']}", json={"industry": "Freight", "profile_data": {"employees": 40}})
    assert res.status_code == 200
    body = res.json()
    assert body["industry"] == "Freight"
    assert body["name"] == v["name"]
    assert body["profile_data"] == {"employees": 40}


def test_update_requires_fields(client, make_vendor):
    v = make_vendor()
    assert client.put(f"/vendors/{v['id']}", json={}).status_code == 400
    assert client.put(f"/vendors/{v['id']}", json={"name": None}).status_code == 400


def test_delete_vendor_cascades(client, make_vendor, add_event):
    v = make_vendor()
    add_event(v["id"], "A regulatory investigation was opened.")
    assert client.post(f"/vendors/{v['id']}/analyze").status_code == 200

    assert client.delete(f"/vendors/{v['id']}").status_code == 204
    assert client.get(f"/vendors/{v['id']}").status_code == 404
    assert client.delete(f"/vendors/{v['id']}").status_code == 404

    import database
    assert database.risk_events_collection.count_documents({"vendor_id": v["id"]}) == 0
    assert database.analysis_results_collection.count_documents({"vendor_id": v["id"]}) == 0


def test_malformed_and_missing_ids(client):
    for method, path in [("get", "/vendors/not-an-id"), ("put", "/vendors/123"), ("delete", "/vendors/zzz"),
                         ("post", "/vendors/bad/analyze"), ("get", "/vendors/bad/analyses"),
                         ("get", "/vendors/bad/risk-events")]:
        kwargs = {"json": {"name": "x"}} if method == "put" else {}
        res = getattr(client, method)(path, **kwargs)
        assert res.status_code == 400, (method, path, res.status_code)
        assert res.json() == {"detail": "Invalid vendor ID"}

    missing = str(ObjectId())
    assert client.get(f"/vendors/{missing}").status_code == 404
    assert client.post(f"/vendors/{missing}/analyze").status_code == 404
    assert client.get(f"/vendors/{missing}/analyses").status_code == 404
    assert client.get("/vendors/" + "a" * 100).status_code == 422  # path length bound


def test_vendor_validation_errors(client):
    base = {"name": "Ok", "industry": "Ok", "geography": "Ok"}
    bad_bodies = [
        {"industry": "x", "geography": "y"},                         # missing name
        {**base, "name": ""},                                        # empty
        {**base, "name": "   "},                                     # whitespace only
        {**base, "name": "x" * (MAX_NAME_LEN + 1)},                  # too long
        {**base, "unexpected": "field"},                             # extra field
        {**base, "profile_data": {"$where": "1"}},                   # operator-like key
        {**base, "profile_data": {"a.b": "1"}},                      # dotted key
        {**base, "profile_data": {"nested": {"x": 1}}},              # non-scalar value
        {**base, "profile_data": {"k": "v" * 1001}},                 # value too long
        {**base, "profile_data": {f"k{i}": i for i in range(MAX_PROFILE_FIELDS + 1)}},
    ]
    for body in bad_bodies:
        res = client.post("/vendors", json=body)
        assert res.status_code == 422, body
    assert client.get("/vendors").json() == []


def test_validation_error_does_not_leak_internals(client):
    res = client.post("/vendors", content=b"{not json", headers={"Content-Type": "application/json"})
    assert res.status_code == 422
    assert "Traceback" not in res.text and "pymongo" not in res.text


def test_malformed_and_heterogeneous_payloads(client):
    base = {"name": "Ok", "industry": "Ok", "geography": "Ok"}
    malformed = [
        [base],                                        # array instead of object
        {**base, "name": 123},                         # wrong type
        {**base, "profile_data": ["a", "b"]},          # list instead of mapping
        {**base, "profile_data": {"k": [1, 2]}},       # list value
        {**base, "profile_data": {"k": {"$gt": ""}}},  # operator-shaped value
        "just a string",
    ]
    for body in malformed:
        res = client.post("/vendors", json=body)
        assert res.status_code == 422, body
        assert "Traceback" not in res.text

    # Heterogeneous but valid: mixed scalar types, unicode, nulls, whitespace trimmed.
    ok = client.post("/vendors", json={**base, "name": "  Société Générale Services  ", "profile_data": {
        "tier": "critical", "spend_usd": 1.5e6, "employees": 42, "soc2": True, "notes": None, "région": "EU"}})
    assert ok.status_code == 201
    body = ok.json()
    assert body["name"] == "Société Générale Services"
    assert body["profile_data"] == {"tier": "critical", "spend_usd": 1500000.0, "employees": 42, "soc2": True,
                                    "notes": None, "région": "EU"}
