from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from securecode.adapters.postgres.models import SubscriptionPaymentTransaction
from securecode.application.subscription_upgrade import (
    BillingRuleError,
    TX_APPLIED,
    TX_AUTHORIZED,
    TX_CANCELLED,
    TX_CREATED,
    TX_PENDING_PAYMENT,
    TX_RECONCILIATION_REQUIRED,
    TX_REJECTED,
    can_transition,
    resolve_upgrade_quote,
    transition_transaction,
    validate_provider_result,
)

CATALOG = {
    "pro": {"id": "pro", "name": "Pro", "price_clp": 150025, "analyst_limit": 3, "features": []},
    "premium": {"id": "premium", "name": "Premium", "price_clp": 375064, "analyst_limit": 10, "features": []},
}


def test_resolve_upgrade_quote_uses_server_catalog():
    quote = resolve_upgrade_quote("pro", "premium", CATALOG)
    assert quote == {
        "from_plan_id": "pro",
        "to_plan_id": "premium",
        "amount_clp": 375064,
        "currency": "CLP",
        "period_days": 30,
    }


def test_resolve_upgrade_quote_rejects_already_premium_and_invalid_paths():
    with pytest.raises(BillingRuleError, match="ya tiene el plan"):
        resolve_upgrade_quote("premium", "premium", CATALOG)
    with pytest.raises(BillingRuleError, match="Solo está disponible"):
        resolve_upgrade_quote("premium", "pro", CATALOG)


def test_transaction_state_transitions():
    now = datetime.now(UTC)
    tx = SubscriptionPaymentTransaction(
        id=uuid4(),
        organization_id=uuid4(),
        user_id=uuid4(),
        from_plan_id="pro",
        to_plan_id="premium",
        amount_clp=375064,
        buy_order="SCU123456",
        session_id="sess123",
        status=TX_CREATED,
        created_at=now,
        updated_at=now,
    )
    assert can_transition(TX_CREATED, TX_PENDING_PAYMENT)
    assert can_transition(TX_PENDING_PAYMENT, TX_AUTHORIZED)
    assert can_transition(TX_AUTHORIZED, TX_APPLIED)
    assert can_transition(TX_AUTHORIZED, TX_RECONCILIATION_REQUIRED)
    assert can_transition(TX_RECONCILIATION_REQUIRED, TX_APPLIED)
    assert not can_transition(TX_APPLIED, TX_PENDING_PAYMENT)
    assert not can_transition(TX_REJECTED, TX_APPLIED)
    assert not can_transition(TX_CANCELLED, TX_APPLIED)

    transition_transaction(tx, TX_PENDING_PAYMENT, now=now)
    transition_transaction(tx, TX_AUTHORIZED, now=now)
    transition_transaction(tx, TX_APPLIED, now=now)
    with pytest.raises(BillingRuleError, match="Invalid transaction state transition"):
        transition_transaction(tx, TX_REJECTED, now=now)


def test_validate_provider_result_checks_order_session_and_amount():
    now = datetime.now(UTC)
    tx = SubscriptionPaymentTransaction(
        id=uuid4(),
        organization_id=uuid4(),
        user_id=uuid4(),
        from_plan_id="pro",
        to_plan_id="premium",
        amount_clp=375064,
        buy_order="SCUORDER01",
        session_id="SESS01",
        status=TX_PENDING_PAYMENT,
        created_at=now,
        updated_at=now,
    )
    validate_provider_result(tx, {"buy_order": "SCUORDER01", "session_id": "SESS01", "amount": 375064})

    with pytest.raises(BillingRuleError, match="buy_order mismatch"):
        validate_provider_result(tx, {"buy_order": "OTHER", "session_id": "SESS01", "amount": 375064})
    with pytest.raises(BillingRuleError, match="session_id mismatch"):
        validate_provider_result(tx, {"buy_order": "SCUORDER01", "session_id": "OTHER", "amount": 375064})
    with pytest.raises(BillingRuleError, match="amount mismatch"):
        validate_provider_result(tx, {"buy_order": "SCUORDER01", "session_id": "SESS01", "amount": 100})
