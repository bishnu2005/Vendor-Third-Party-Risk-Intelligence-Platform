import database
import main
from fastapi.testclient import TestClient
from seed_demo import DEMO_VENDORS, seed_demo_data

EXPECTED = {
    "Northwind Payments": (90.0, "Critical"),
    "Bluepeak Logistics": (50.0, "High"),
    "Helix Cloud Analytics": (40.0, "Medium"),
    "Meridian Components": (30.0, "Medium"),
    "Clearwater Office Supplies": (0.0, "Low"),
}


def test_seed_creates_labeled_demo_vendors_with_expected_scores(client):
    created = seed_demo_data()
    assert {c["vendor"]: (c["score"], c["risk_tier"]) for c in created} == EXPECTED
    vendors = client.get("/vendors").json()
    assert len(vendors) == len(DEMO_VENDORS)
    assert all(v["is_demo"] for v in vendors)
    by_name = {v["name"]: v for v in vendors}
    assert by_name["Northwind Payments"]["latest_analysis"]["risk_tier"] == "Critical"
    # Heterogeneous profiles survive as typed values.
    assert by_name["Meridian Components"]["profile_data"]["on_time_delivery_pct"] == 96.5
    assert by_name["Bluepeak Logistics"]["profile_data"]["iso27001_certified"] is False


def test_seed_is_idempotent_and_never_touches_user_data(client, make_vendor):
    user = make_vendor(name="Real Customer Vendor")
    assert seed_demo_data(only_if_empty=True) == []          # not empty: startup seeding does nothing
    assert len(seed_demo_data()) == len(DEMO_VENDORS)        # explicit run adds demo vendors alongside
    assert seed_demo_data() == []                            # second run: nothing new
    assert client.get(f"/vendors/{user['id']}").json()["is_demo"] is False
    assert database.vendors_collection.count_documents({"is_demo": True}) == len(DEMO_VENDORS)


def test_clients_cannot_create_demo_flag(client):
    res = client.post("/vendors", json={"name": "x", "industry": "y", "geography": "z", "is_demo": True})
    assert res.status_code == 422


def test_startup_seeds_only_when_flag_set_and_db_empty(monkeypatch):
    monkeypatch.setenv("SEED_DEMO_DATA", "true")
    with TestClient(main.app):
        pass
    assert database.vendors_collection.count_documents({"is_demo": True}) == len(DEMO_VENDORS)
    monkeypatch.delenv("SEED_DEMO_DATA")
