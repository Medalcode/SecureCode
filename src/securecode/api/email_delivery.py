"""Minimal transactional-email adapter for Resend.

The adapter deliberately uses the HTTPS API directly so the production image
does not need another SDK dependency.  It accepts only fully rendered email
content; templates and account-token policy remain in the API layer.
"""

from __future__ import annotations

import json
import logging
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


logger = logging.getLogger(__name__)


class EmailDeliveryError(RuntimeError):
    """Raised when the configured provider cannot accept an email."""


def _bounded_timeout() -> int:
    try:
        return min(max(int(os.environ.get("RESEND_TIMEOUT_SECONDS", "10")), 1), 30)
    except ValueError:
        return 10


def send_resend_email(*, to: str, subject: str, html: str, text: str, idempotency_key: str) -> None:
    """Submit a transactional message to Resend without logging secrets.

    ``RESEND_API_KEY`` and ``RESEND_FROM_EMAIL`` are injected at runtime from
    Secret Manager.  Resend supports an Idempotency-Key header, which prevents
    a retry of the same token email from generating duplicate deliveries.
    """
    api_key = os.environ.get("RESEND_API_KEY", "").strip()
    sender = os.environ.get("RESEND_FROM_EMAIL", "").strip()
    if not api_key or not sender:
        logger.warning("email_delivery.configuration_missing")
        raise EmailDeliveryError("Transactional email is not configured")

    payload = json.dumps({
        "from": sender,
        "to": [to],
        "subject": subject,
        "html": html,
        "text": text,
    }).encode("utf-8")
    request = Request(
        "https://api.resend.com/emails",
        data=payload,
        method="POST",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": "SecureCode/1.0",
            "Idempotency-Key": idempotency_key,
        },
    )
    try:
        with urlopen(request, timeout=_bounded_timeout()) as response:
            if not 200 <= response.status < 300:
                logger.warning("email_delivery.http_error", extra={"provider_status": response.status})
                raise EmailDeliveryError("Transactional email provider rejected the request")
    except HTTPError as error:
        logger.warning("email_delivery.http_error", extra={"provider_status": error.code})
        raise EmailDeliveryError("Transactional email delivery failed") from error
    except TimeoutError as error:
        logger.warning("email_delivery.timeout")
        raise EmailDeliveryError("Transactional email delivery failed") from error
    except URLError as error:
        event = (
            "email_delivery.timeout" if isinstance(error.reason, TimeoutError)
            else "email_delivery.connection_error"
        )
        logger.warning(event)
        raise EmailDeliveryError("Transactional email delivery failed") from error
