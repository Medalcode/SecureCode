"""Domain rules and transactional application service for Pro -> Premium upgrades."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import UTC, datetime, timedelta
import logging
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from securecode.adapters.postgres.models import (
    SubscriptionEvent,
    SubscriptionPaymentTransaction,
    UserAuditEvent,
    UserSubscription,
)
from securecode.observability import log_critical_error, log_event

SUBSCRIPTION_PERIOD = timedelta(days=30)

TX_CREATED = "CREATED"
TX_PENDING_PAYMENT = "PENDING_PAYMENT"
TX_AUTHORIZED = "AUTHORIZED"
TX_APPLIED = "APPLIED"
TX_REJECTED = "REJECTED"
TX_CANCELLED = "CANCELLED"
TX_EXPIRED = "EXPIRED"
TX_RECONCILIATION_REQUIRED = "RECONCILIATION_REQUIRED"

ALLOWED_TRANSITIONS: dict[str, frozenset[str]] = {
    TX_CREATED: frozenset({TX_PENDING_PAYMENT, TX_CANCELLED, TX_REJECTED, TX_EXPIRED}),
    TX_PENDING_PAYMENT: frozenset({TX_AUTHORIZED, TX_REJECTED, TX_CANCELLED, TX_EXPIRED, TX_RECONCILIATION_REQUIRED}),
    TX_AUTHORIZED: frozenset({TX_APPLIED, TX_RECONCILIATION_REQUIRED}),
    TX_RECONCILIATION_REQUIRED: frozenset({TX_APPLIED, TX_REJECTED, TX_CANCELLED, TX_EXPIRED}),
    TX_APPLIED: frozenset(),
    TX_REJECTED: frozenset(),
    TX_CANCELLED: frozenset(),
    TX_EXPIRED: frozenset(),
}


class BillingRuleError(ValueError):
    """Raised when a billing business rule or state transition is violated."""


def can_transition(current: str, target: str) -> bool:
    return target in ALLOWED_TRANSITIONS.get(current, frozenset())


def transition_transaction(tx: SubscriptionPaymentTransaction, target: str, *, now: datetime | None = None) -> None:
    if tx.status == target:
        return
    if not can_transition(tx.status, target):
        raise BillingRuleError(f"Invalid transaction state transition: {tx.status} -> {target}")
    tx.status = target
    tx.updated_at = now or datetime.now(UTC)


def resolve_upgrade_quote(
    current_plan_id: str,
    target_plan_id: str,
    catalog: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    """Resolve authoritative upgrade pricing strictly from the server-side catalog."""
    if current_plan_id == target_plan_id:
        raise BillingRuleError("La organización ya tiene el plan seleccionado activo")
    if current_plan_id != "pro" or target_plan_id != "premium":
        raise BillingRuleError("Solo está disponible el cambio comercial de Pro a Premium")
    target = catalog.get(target_plan_id)
    if not target:
        raise BillingRuleError("El plan solicitado no existe en el catálogo")
    amount_clp = int(target["price_clp"])
    if amount_clp <= 0:
        raise BillingRuleError("El importe del plan debe ser mayor que cero")
    return {
        "from_plan_id": current_plan_id,
        "to_plan_id": target_plan_id,
        "amount_clp": amount_clp,
        "currency": "CLP",
        "period_days": SUBSCRIPTION_PERIOD.days,
    }


def apply_authorized_upgrade(
    session: Session,
    tx: SubscriptionPaymentTransaction,
    *,
    now: datetime | None = None,
) -> bool:
    """Atomically apply an authorized Pro -> Premium upgrade. Idempotent if already APPLIED."""
    if tx.status == TX_APPLIED:
        return True
    if tx.status not in {TX_AUTHORIZED, TX_RECONCILIATION_REQUIRED}:
        raise BillingRuleError(f"Cannot apply transaction in state {tx.status}")

    effective_at = now or datetime.now(UTC)
    try:
        subscription = (
            session.query(UserSubscription)
            .filter(UserSubscription.user_id == tx.user_id)
            .first()
        )
        if subscription is None:
            subscription = UserSubscription(
                user_id=tx.user_id,
                plan_id=tx.to_plan_id,
                started_at=effective_at,
                expires_at=effective_at + SUBSCRIPTION_PERIOD,
                last_changed_at=effective_at,
            )
            session.add(subscription)
        else:
            subscription.plan_id = tx.to_plan_id
            subscription.started_at = effective_at
            subscription.expires_at = effective_at + SUBSCRIPTION_PERIOD
            subscription.last_changed_at = effective_at

        session.add(
            SubscriptionEvent(
                id=uuid4(),
                user_id=tx.user_id,
                previous_plan_id=tx.from_plan_id,
                new_plan_id=tx.to_plan_id,
                occurred_at=effective_at,
                effective_from=effective_at,
                effective_until=effective_at + SUBSCRIPTION_PERIOD,
                event_type="plan_upgraded_webpay_sandbox",
            )
        )
        session.add(
            UserAuditEvent(
                id=uuid4(),
                actor_user_id=tx.user_id,
                target_user_id=tx.user_id,
                action="subscription_upgraded_webpay_sandbox",
                details={
                    "organization_id": str(tx.organization_id),
                    "transaction_id": str(tx.id),
                    "buy_order": tx.buy_order,
                    "from_plan_id": tx.from_plan_id,
                    "to_plan_id": tx.to_plan_id,
                    "amount_clp": tx.amount_clp,
                    "currency": tx.currency,
                    "environment": tx.environment,
                    "is_sandbox": tx.is_sandbox,
                },
                created_at=effective_at,
            )
        )
        tx.status = TX_APPLIED
        tx.applied_at = effective_at
        tx.failure_reason = None
        tx.updated_at = effective_at
        session.commit()
        log_event(
            logging.INFO,
            "billing.subscription.updated",
            operation="apply_upgrade",
            outcome="RESULT",
        )
        return True
    except SQLAlchemyError as exc:
        session.rollback()
        log_critical_error(
            "billing.reconciliation.required",
            error_type=type(exc).__name__,
            operation="apply_upgrade",
            outcome="TECHNICAL_ERROR",
        )
        try:
            refreshed = (
                session.query(SubscriptionPaymentTransaction)
                .filter(SubscriptionPaymentTransaction.id == tx.id)
                .first()
            )
            if refreshed is not None and refreshed.status != TX_APPLIED:
                refreshed.status = TX_RECONCILIATION_REQUIRED
                refreshed.failure_reason = f"Persistence error after authorization: {type(exc).__name__}"
                refreshed.updated_at = effective_at
                session.commit()
        except Exception:
            session.rollback()
        return False


def serialize_transaction(tx: SubscriptionPaymentTransaction) -> dict[str, Any]:
    return {
        "id": str(tx.id),
        "organization_id": str(tx.organization_id),
        "user_id": str(tx.user_id),
        "from_plan_id": tx.from_plan_id,
        "to_plan_id": tx.to_plan_id,
        "amount_clp": tx.amount_clp,
        "currency": tx.currency,
        "provider": tx.provider,
        "environment": tx.environment,
        "is_sandbox": tx.is_sandbox,
        "buy_order": tx.buy_order,
        "status": tx.status,
        "authorization_code": tx.authorization_code,
        "response_code": tx.response_code,
        "provider_status": tx.provider_status,
        "applied_at": tx.applied_at.isoformat() if tx.applied_at else None,
        "failure_reason": tx.failure_reason,
        "created_at": tx.created_at.isoformat() if tx.created_at else None,
        "updated_at": tx.updated_at.isoformat() if tx.updated_at else None,
    }


def reconcile_transaction(
    session: Session,
    tx: SubscriptionPaymentTransaction,
    fetch_provider_status: Callable[[str], Mapping[str, Any]] | None = None,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Reconcile an authorized or pending transaction safely without charging again."""
    effective_at = now or datetime.now(UTC)
    if tx.status == TX_APPLIED:
        return serialize_transaction(tx)

    if tx.status in {TX_AUTHORIZED, TX_RECONCILIATION_REQUIRED} and tx.response_code == 0:
        apply_authorized_upgrade(session, tx, now=effective_at)
        session.refresh(tx)
        return serialize_transaction(tx)

    if tx.status == TX_PENDING_PAYMENT and tx.provider_token and fetch_provider_status is not None:
        result = fetch_provider_status(tx.provider_token)
        validate_provider_result(tx, result)
        provider_status = str(result.get("status", "UNKNOWN"))[:64]
        response_code = result.get("response_code")
        tx.provider_status = provider_status
        tx.response_code = int(response_code) if response_code is not None else None
        tx.authorization_code = str(result.get("authorization_code"))[:32] if result.get("authorization_code") else None
        if provider_status == "AUTHORIZED" and response_code == 0:
            tx.status = TX_AUTHORIZED
            tx.updated_at = effective_at
            session.commit()
            apply_authorized_upgrade(session, tx, now=effective_at)
        elif provider_status in {"FAILED", "REJECTED", "REVERSED"}:
            tx.status = TX_REJECTED
            tx.failure_reason = f"Provider status: {provider_status}"
            tx.updated_at = effective_at
            session.commit()
        session.refresh(tx)
        return serialize_transaction(tx)

    return serialize_transaction(tx)


def validate_provider_result(tx: SubscriptionPaymentTransaction, result: Mapping[str, Any]) -> None:
    """Ensure provider response matches the exact persisted transaction."""
    buy_order = result.get("buy_order")
    session_id = result.get("session_id")
    amount = result.get("amount")
    if buy_order != tx.buy_order:
        raise BillingRuleError("Provider buy_order mismatch")
    if session_id != tx.session_id:
        raise BillingRuleError("Provider session_id mismatch")
    if isinstance(amount, bool) or amount is None or int(amount) != tx.amount_clp:
        raise BillingRuleError("Provider amount mismatch")


def get_owner_organization_id(session: Session, user_id: UUID) -> UUID | None:
    from securecode.adapters.postgres.models import OrganizationMembership

    membership = (
        session.query(OrganizationMembership)
        .filter(OrganizationMembership.user_id == user_id)
        .first()
    )
    return membership.organization_id if membership else None
