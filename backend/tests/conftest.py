"""Shared fixtures.

Tests run against a real MongoDB (the docker-compose `mongodb` service) but in a
separate database, so application data is never touched. The real Groq API is
never called: GROQ_API_KEY is removed for every test, and tests that exercise
the HTTP path install an httpx.MockTransport.
"""
import os

# Must be set before `database` is imported anywhere.
os.environ["MONGO_DB_NAME"] = os.getenv("TEST_MONGO_DB_NAME", "vendor_risk_test")

import httpx  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import database  # noqa: E402
import llm  # noqa: E402
from main import app  # noqa: E402

assert database.db.name.endswith("_test"), "Refusing to run tests against a non-test database"


@pytest.fixture(autouse=True)
def clean_db():
    for coll in (database.vendors_collection, database.risk_events_collection, database.analysis_results_collection):
        coll.delete_many({})
    yield


@pytest.fixture(autouse=True)
def isolate_llm(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.setattr(llm, "TRANSPORT", None)
    yield


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def make_vendor(client):
    def _make(**overrides):
        body = {"name": "Acme Logistics", "industry": "Logistics", "geography": "EMEA", "profile_data": {}}
        body.update(overrides)
        res = client.post("/vendors", json=body)
        assert res.status_code == 201, res.text
        return res.json()

    return _make


@pytest.fixture
def add_event(client):
    def _add(vendor_id, text, source="Audit report", category=None):
        body = {"source": source, "event_text": text}
        if category:
            body["category"] = category
        res = client.post(f"/vendors/{vendor_id}/risk-events", json=body)
        assert res.status_code == 201, res.text
        return res.json()

    return _add


class GroqMock:
    """Records requests and replies like Groq's OpenAI-compatible endpoint."""

    def __init__(self, status_code=200, content="Mock explanation of the deterministic result.", raise_exc=None,
                 raw_body=None):
        self.status_code = status_code
        self.content = content
        self.raise_exc = raise_exc
        self.raw_body = raw_body
        self.requests = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.raise_exc is not None:
            raise self.raise_exc
        if self.raw_body is not None:
            return httpx.Response(self.status_code, content=self.raw_body)
        if self.status_code != 200:
            return httpx.Response(self.status_code, json={"error": {"message": "mock error"}})
        return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": self.content}}]})


@pytest.fixture
def groq(monkeypatch):
    """Install a Groq mock and a fake API key. Returns a configurer."""

    def _install(**kwargs):
        mock = GroqMock(**kwargs)
        monkeypatch.setenv("GROQ_API_KEY", "test-key-not-real")
        monkeypatch.setattr(llm, "TRANSPORT", httpx.MockTransport(mock.handler))
        return mock

    return _install
