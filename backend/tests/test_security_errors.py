from fastapi.testclient import TestClient
from pymongo.errors import ServerSelectionTimeoutError

import main


class BrokenCollection:
    def __getattr__(self, name):
        def fail(*args, **kwargs):
            raise ServerSelectionTimeoutError("mongodb://secret-host:27017 connection refused")
        return fail


def test_database_outage_returns_clean_503(monkeypatch):
    monkeypatch.setattr(main, "vendors_collection", BrokenCollection())
    with TestClient(main.app, raise_server_exceptions=False) as c:
        res = c.get("/vendors")
    assert res.status_code == 503
    assert res.json() == {"detail": "Database unavailable. Please try again shortly."}
    assert "secret-host" not in res.text


def test_unhandled_exception_returns_generic_500(monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("internal detail: /app/secret.py line 42")

    monkeypatch.setattr(main, "run_nlp_evaluation", boom)
    with TestClient(main.app, raise_server_exceptions=False) as c:
        res = c.get("/analytics/evaluation", headers={"Origin": "http://localhost:3000"})
    assert res.status_code == 500
    assert res.json() == {"detail": "Internal server error."}
    assert "secret" not in res.text and "Traceback" not in res.text
    assert res.headers.get("access-control-allow-origin") == "http://localhost:3000"


def test_health_does_not_leak_errors(client):
    body = client.get("/health").json()
    assert body["status"] == "ok" and body["database"] in ("connected", "disconnected")


def test_cors_allows_configured_origin_only(client):
    ok = client.options("/vendors", headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "POST"})
    assert ok.status_code == 200
    assert ok.headers["access-control-allow-origin"] == "http://localhost:3000"

    bad = client.options("/vendors", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in bad.headers


def test_allowed_origins_parsing(monkeypatch):
    monkeypatch.setenv("ALLOWED_ORIGINS", " https://a.onrender.com/ ,https://b.example,, ")
    assert main._allowed_origins() == ["https://a.onrender.com", "https://b.example"]
    monkeypatch.delenv("ALLOWED_ORIGINS")
    assert main._allowed_origins() == ["http://localhost:3000"]
