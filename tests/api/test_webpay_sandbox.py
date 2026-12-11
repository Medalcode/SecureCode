from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from securecode.api.app import app
from securecode.api.dependencies import get_current_user, get_db_session
from securecode.api import webpay_sandbox as webpay
import securecode.api.app as application


@pytest.fixture
def context(monkeypatch):
    monkeypatch.setenv("WEBPAY_SANDBOX_ENABLED", "true")
    monkeypatch.setenv("JWT_SECRET_KEY", "a-secure-test-secret-with-at-least-32-characters")
    user = SimpleNamespace(id=uuid4(), role="organization_owner")
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_db_session] = lambda: object()
    monkeypatch.setattr(application, "_require_organization_owner", lambda session, user: None)
    yield TestClient(app), user
    app.dependency_overrides.clear()


@pytest.mark.parametrize("method", ["GET", "POST"])
def test_create_and_confirm_authorized_sandbox_payment(context, monkeypatch, method):
    client, user = context
    record = {}

    class FakeTransaction:
        def create(self, order, session, amount, return_url):
            record.update(buy_order=order, session_id=session, amount=amount, return_url=return_url)
            return {"url": webpay.WEBPAY_URL, "token": "abc123"}

        def commit(self, token):
            assert token == "abc123"

        def status(self, token):
            return {**record, "status": "AUTHORIZED", "response_code": 0}

    monkeypatch.setattr(webpay, "_transaction", FakeTransaction)
    created = client.post("/api/v1/webpay/sandbox", json={"amount": 1000}, headers={"origin": "http://testserver"})
    assert created.status_code == 200
    assert record["return_url"] == "http://testserver/api/v1/webpay/sandbox/return"
    callback = client.request(method, "/api/v1/webpay/sandbox/return", **({"params": {"token_ws": "abc123"}} if method == "GET" else {"data": {"token_ws": "abc123"}}), follow_redirects=False)
    assert callback.status_code == 303
    receipt = callback.headers["location"].split("webpay_result=", 1)[1]
    result = client.get("/api/v1/webpay/sandbox/result", params={"receipt": receipt})
    assert result.json()["approved"] is True
    assert result.json()["amount"] == 1000
    user.id = uuid4()
    assert client.get("/api/v1/webpay/sandbox/result", params={"receipt": receipt}).status_code == 400


def test_tampered_result_never_reports_success(context, monkeypatch):
    client, user = context

    class FakeTransaction:
        def commit(self, token):
            pass

        def status(self, token):
            return {"buy_order": "order", "session_id": webpay._session_id(user.id, "order", 1000),
                    "amount": 2000, "status": "AUTHORIZED", "response_code": 0}

    monkeypatch.setattr(webpay, "_transaction", FakeTransaction)
    callback = client.post("/api/v1/webpay/sandbox/return", data={"token_ws": "abc123"}, follow_redirects=False)
    assert callback.headers["location"] == "/app?webpay=unknown"


def test_sandbox_rejects_invalid_amount_and_other_origins(context):
    client, _ = context
    for amount in (True, 49, 1000001, 12.5):
        assert client.post("/api/v1/webpay/sandbox", json={"amount": amount}, headers={"origin": "http://testserver"}).status_code == 422
    assert client.post("/api/v1/webpay/sandbox", json={"amount": 1000}, headers={"origin": "https://evil.example"}).status_code == 403


def test_sandbox_is_disabled_by_default(context, monkeypatch):
    client, _ = context
    monkeypatch.delenv("WEBPAY_SANDBOX_ENABLED")
    assert client.get("/api/v1/webpay/sandbox").json()["enabled"] is False
    assert client.post("/api/v1/webpay/sandbox", json={"amount": 1000}).status_code == 404
