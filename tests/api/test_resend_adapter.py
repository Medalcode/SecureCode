"""Regression coverage for the real transactional email adapter."""
import json
from unittest.mock import MagicMock
from urllib.error import HTTPError, URLError

import pytest

from securecode.api import email_delivery


@pytest.fixture
def configured(monkeypatch):
    monkeypatch.setenv("RESEND_API_KEY", "test-secret")
    monkeypatch.setenv("RESEND_FROM_EMAIL", "sender@example.test")
    monkeypatch.setenv("RESEND_TIMEOUT_SECONDS", "10")


def send():
    email_delivery.send_resend_email(
        to="recipient@example.test", subject="subject",
        html="<p>private-token</p>", text="private-token",
        idempotency_key="private-idempotency",
    )


def test_request_contract(configured, monkeypatch):
    opener = MagicMock()
    opener.return_value.__enter__.return_value.status = 200
    monkeypatch.setattr(email_delivery, "urlopen", opener)
    send()
    request = opener.call_args.args[0]
    assert request.get_header("User-agent") == "SecureCode/1.0"
    assert request.get_header("Authorization") == "Bearer test-secret"
    assert request.get_header("Idempotency-key") == "private-idempotency"
    assert request.get_method() == "POST"
    assert json.loads(request.data)["to"] == ["recipient@example.test"]
    assert opener.call_args.kwargs["timeout"] == 10


@pytest.mark.parametrize(("error", "event"), [
    (HTTPError("https://api.resend.com/emails", 403, "private-token", {}, None),
     "email_delivery.http_error"),
    (URLError("private-token"), "email_delivery.connection_error"),
    (TimeoutError("private-token"), "email_delivery.timeout"),
    (URLError(TimeoutError("private-token")), "email_delivery.timeout"),
])
def test_safe_failure(configured, monkeypatch, caplog, error, event):
    monkeypatch.setattr(email_delivery, "urlopen", MagicMock(side_effect=error))
    with pytest.raises(email_delivery.EmailDeliveryError) as caught:
        send()
    assert caught.value.__cause__ is error
    assert event in caplog.text
    if isinstance(error, HTTPError):
        assert any(getattr(record, "provider_status", None) == 403
                   for record in caplog.records)
    for secret in ("test-secret", "private-token", "private-idempotency",
                   "recipient@example.test"):
        assert secret not in caplog.text


def test_missing_configuration(monkeypatch, caplog):
    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    opener = MagicMock()
    monkeypatch.setattr(email_delivery, "urlopen", opener)
    with pytest.raises(email_delivery.EmailDeliveryError):
        send()
    opener.assert_not_called()
    assert "email_delivery.configuration_missing" in caplog.text
