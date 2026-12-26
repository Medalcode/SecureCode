"""Webpay Plus integration environment only; never handles card details."""
from datetime import UTC, datetime
import hashlib
import hmac
import logging
import os
import re
import time
from urllib.parse import quote
from uuid import UUID, uuid4

import jwt
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field, StrictInt
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from transbank.common.integration_api_keys import IntegrationApiKeys  # type: ignore[import-untyped]
from transbank.common.integration_commerce_codes import IntegrationCommerceCodes  # type: ignore[import-untyped]
from transbank.common.integration_type import IntegrationType  # type: ignore[import-untyped]
from transbank.common.options import WebpayOptions  # type: ignore[import-untyped]
from transbank.webpay.webpay_plus.transaction import Transaction  # type: ignore[import-untyped]

from securecode.adapters.postgres.models import (
    SubscriptionPaymentTransaction,
    User,
    UserAuditEvent,
)
from securecode.api.dependencies import (
    get_current_user,
    get_db_session,
    require_platform_admin,
    require_same_origin,
)
from securecode.application.subscription_upgrade import (
    BillingRuleError,
    TX_AUTHORIZED,
    TX_CANCELLED,
    TX_CREATED,
    TX_PENDING_PAYMENT,
    TX_RECONCILIATION_REQUIRED,
    TX_REJECTED,
    TX_APPLIED,
    apply_authorized_upgrade,
    get_owner_organization_id,
    reconcile_transaction,
    resolve_upgrade_quote,
    serialize_transaction,
    validate_provider_result,
)
from securecode.domain.roles import is_platform_admin
from securecode.observability import log_critical_error, log_event

router = APIRouter()
WEBPAY_URL = "https://webpay3gint.transbank.cl/webpayserver/initTransaction"


def _enabled():
    return os.environ.get("WEBPAY_SANDBOX_ENABLED", "false").lower() == "true"


def _key():
    return hmac.new(os.environ["JWT_SECRET_KEY"].encode(), b"securecode-webpay-sandbox-v1", hashlib.sha256).digest()


def _session_id(user_id, order, amount):
    owner = UUID(str(user_id)).hex
    mac = hmac.new(_key(), f"{owner}:{order}:{amount}".encode(), hashlib.sha256).hexdigest()[:24]
    return owner + mac


def _transaction():
    return Transaction(WebpayOptions(IntegrationCommerceCodes.WEBPAY_PLUS, IntegrationApiKeys.WEBPAY, IntegrationType.TEST))


class PaymentRequest(BaseModel):
    amount: StrictInt = Field(ge=50, le=1000000)


@router.get("/api/v1/webpay/sandbox")
def sandbox_configuration(user: User = Depends(get_current_user)):
    return {"enabled": _enabled(), "environment": "integration"}


@router.post("/api/v1/webpay/sandbox")
def create_payment(body: PaymentRequest, request: Request, user: User = Depends(get_current_user), session: Session = Depends(get_db_session)):
    from securecode.api.app import _require_organization_owner

    if not _enabled():
        raise HTTPException(404, "Webpay de prueba no está habilitado")
    _require_organization_owner(session, user)
    require_same_origin(request)
    origin = request.headers["origin"].rstrip("/")
    order = uuid4().hex[:24]
    session_id = _session_id(user.id, order, body.amount)
    try:
        response = _transaction().create(order, session_id, body.amount, origin + "/api/v1/webpay/sandbox/return")
        if response.get("url") != WEBPAY_URL or not re.fullmatch(r"[A-Za-z0-9]{1,128}", response.get("token", "")):
            raise ValueError("Unexpected Webpay integration response")
    except Exception:
        raise HTTPException(502, "No fue posible iniciar la transacción de prueba en Transbank") from None
    return {"url": WEBPAY_URL, "token": response["token"]}


async def _payment_return(request: Request):
    if not _enabled():
        raise HTTPException(404)
    form = await request.form() if request.method == "POST" else request.query_params
    token = form.get("token_ws")
    if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9]{1,128}", token):
        return RedirectResponse("/app?webpay=cancelled", status_code=303)
    transaction = _transaction()
    try:
        try:
            await run_in_threadpool(transaction.commit, token)
        except Exception:
            # A timeout or duplicate callback may have already committed it.
            pass
        result = await run_in_threadpool(transaction.status, token)
        order, amount, session_id = result["buy_order"], result["amount"], result["session_id"]
        if isinstance(amount, bool) or int(amount) != amount or not 50 <= int(amount) <= 1000000:
            raise ValueError("Invalid amount")
        owner = UUID(hex=session_id[:32])
        if not hmac.compare_digest(session_id, _session_id(owner, order, int(amount))):
            raise ValueError("Transaction does not belong to this integration")
        approved = result.get("status") == "AUTHORIZED" and result.get("response_code") == 0
        payload = {"sub": str(owner), "aud": "webpay-sandbox-result", "exp": int(time.time()) + 900,
                   "approved": approved, "status": str(result.get("status", "UNKNOWN"))[:64],
                   "amount": int(amount), "order": order}
        receipt = jwt.encode(payload, _key(), algorithm="HS256")
        return RedirectResponse("/app?webpay_result=" + receipt, status_code=303, headers={"Cache-Control": "no-store"})
    except Exception:
        return RedirectResponse("/app?webpay=unknown", status_code=303, headers={"Cache-Control": "no-store"})


@router.get("/api/v1/webpay/sandbox/return", operation_id="webpay_sandbox_payment_return_get")
async def payment_return(request: Request):
    return await _payment_return(request)


@router.post("/api/v1/webpay/sandbox/return", operation_id="webpay_sandbox_payment_return_post")
async def payment_return_post(request: Request):
    return await _payment_return(request)


@router.get("/api/v1/webpay/sandbox/result")
def payment_result(receipt: str, user: User = Depends(get_current_user), session: Session = Depends(get_db_session)):
    from securecode.api.app import _require_organization_owner

    if not _enabled():
        raise HTTPException(404)
    _require_organization_owner(session, user)
    try:
        result = jwt.decode(receipt, _key(), algorithms=["HS256"], audience="webpay-sandbox-result")
        if result["sub"] != str(user.id):
            raise ValueError("Wrong owner")
    except (jwt.PyJWTError, KeyError, ValueError):
        raise HTTPException(400, "El resultado no es válido o ha expirado") from None
    return {key: result[key] for key in ("approved", "status", "amount", "order")}


@router.post("/api/v1/billing/upgrades/premium")
def start_premium_upgrade(
    request: Request,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db_session),
):
    """Initiate a server-priced Pro -> Premium upgrade via Webpay Plus Sandbox."""
    from securecode.api.app import _PLAN_CATALOG, _ensure_subscription, _require_organization_owner

    if not _enabled():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Webpay de prueba no está habilitado")
    _require_organization_owner(session, user)
    require_same_origin(request)
    organization_id = get_owner_organization_id(session, user.id)
    if organization_id is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No se encontró una organización asociada al propietario")

    subscription = _ensure_subscription(session, user.id)
    try:
        quote_data = resolve_upgrade_quote(subscription.plan_id, "premium", _PLAN_CATALOG)
    except BillingRuleError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc

    pending_recon = (
        session.query(SubscriptionPaymentTransaction)
        .filter(
            SubscriptionPaymentTransaction.organization_id == organization_id,
            SubscriptionPaymentTransaction.status.in_((TX_AUTHORIZED, TX_RECONCILIATION_REQUIRED)),
        )
        .first()
    )
    if pending_recon is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Ya existe un pago autorizado pendiente de conciliación para esta organización. No pagues nuevamente.",
        )

    now = datetime.now(UTC)
    tx_id = uuid4()
    buy_order = f"SCU{tx_id.hex[:20].upper()}"
    amount_clp = int(quote_data["amount_clp"])
    session_id = _session_id(user.id, buy_order, amount_clp)
    origin = request.headers["origin"].rstrip("/")
    return_url = f"{origin}/api/v1/billing/upgrades/return"

    tx = SubscriptionPaymentTransaction(
        id=tx_id,
        organization_id=organization_id,
        user_id=user.id,
        from_plan_id=quote_data["from_plan_id"],
        to_plan_id=quote_data["to_plan_id"],
        amount_clp=amount_clp,
        currency="CLP",
        provider="webpay_plus_sandbox",
        environment="sandbox",
        is_sandbox=True,
        buy_order=buy_order,
        session_id=session_id,
        status=TX_CREATED,
        created_at=now,
        updated_at=now,
    )
    session.add(tx)
    session.add(
        UserAuditEvent(
            id=uuid4(),
            actor_user_id=user.id,
            target_user_id=user.id,
            action="billing_upgrade_requested",
            details={
                "organization_id": str(organization_id),
                "transaction_id": str(tx_id),
                "buy_order": buy_order,
                "from_plan_id": quote_data["from_plan_id"],
                "to_plan_id": quote_data["to_plan_id"],
                "amount_clp": amount_clp,
                "environment": "sandbox",
                "is_sandbox": True,
            },
            created_at=now,
        )
    )
    session.commit()
    log_event(logging.INFO, "billing.upgrade.requested", operation="start_premium_upgrade", outcome="RESULT")

    try:
        response = _transaction().create(buy_order, session_id, amount_clp, return_url)
        provider_token = response.get("token", "")
        if response.get("url") != WEBPAY_URL or not re.fullmatch(r"[A-Za-z0-9]{1,128}", provider_token):
            raise ValueError("Unexpected Webpay integration response")
    except Exception:
        tx.status = TX_REJECTED
        tx.failure_reason = "No fue posible iniciar la transacción en Transbank"
        tx.updated_at = datetime.now(UTC)
        session.commit()
        log_critical_error("billing.payment.create_failed", operation="start_premium_upgrade", outcome="TECHNICAL_ERROR")
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            "No fue posible iniciar la transacción de prueba en Transbank",
        ) from None

    tx.provider_token = provider_token
    tx.status = TX_PENDING_PAYMENT
    tx.updated_at = datetime.now(UTC)
    session.commit()
    log_event(logging.INFO, "billing.payment.created", operation="start_premium_upgrade", outcome="RESULT")

    return {
        "transaction_id": str(tx.id),
        "buy_order": tx.buy_order,
        "url": WEBPAY_URL,
        "token": provider_token,
        "amount_clp": tx.amount_clp,
        "currency": tx.currency,
        "from_plan_id": tx.from_plan_id,
        "to_plan_id": tx.to_plan_id,
        "environment": tx.environment,
        "is_sandbox": tx.is_sandbox,
    }


async def _premium_upgrade_return(request: Request, session: Session):
    """Handle Webpay Plus Sandbox return callback and verify before upgrading."""
    if not _enabled():
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    form = await request.form() if request.method == "POST" else request.query_params
    token = form.get("token_ws")
    tbk_order = form.get("TBK_ORDEN_COMPRA")

    if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9]{1,128}", token):
        if isinstance(tbk_order, str) and tbk_order.strip():
            tx = (
                session.query(SubscriptionPaymentTransaction)
                .filter(SubscriptionPaymentTransaction.buy_order == tbk_order.strip())
                .first()
            )
            if tx is not None and tx.status == TX_PENDING_PAYMENT:
                tx.status = TX_CANCELLED
                tx.failure_reason = "Pago cancelado por el usuario en Webpay"
                tx.updated_at = datetime.now(UTC)
                session.commit()
                log_event(logging.INFO, "billing.payment.cancelled", operation="upgrade_return", outcome="RESULT")
        return RedirectResponse("/app?billing_status=cancelled", status_code=303, headers={"Cache-Control": "no-store"})

    tx = (
        session.query(SubscriptionPaymentTransaction)
        .filter(SubscriptionPaymentTransaction.provider_token == token)
        .first()
    )
    if tx is None:
        return RedirectResponse("/app?billing_status=unknown", status_code=303, headers={"Cache-Control": "no-store"})

    if tx.status == TX_APPLIED:
        return RedirectResponse(
            f"/app?billing_status=applied&order={quote(tx.buy_order, safe='')}",
            status_code=303,
            headers={"Cache-Control": "no-store"},
        )

    transaction = _transaction()
    try:
        try:
            await run_in_threadpool(transaction.commit, token)
        except Exception:
            # Duplicate callback or timeout may have already committed at Transbank.
            pass
        result = await run_in_threadpool(transaction.status, token)
        validate_provider_result(tx, result)
    except Exception:
        log_critical_error("billing.payment.verification_failed", operation="upgrade_return", outcome="TECHNICAL_ERROR")
        return RedirectResponse(
            f"/app?billing_status=unknown&order={quote(tx.buy_order, safe='')}",
            status_code=303,
            headers={"Cache-Control": "no-store"},
        )

    now = datetime.now(UTC)
    provider_status = str(result.get("status", "UNKNOWN"))[:64]
    response_code = result.get("response_code")
    auth_code = result.get("authorization_code")

    tx.provider_status = provider_status
    tx.response_code = int(response_code) if response_code is not None else None
    tx.authorization_code = str(auth_code)[:32] if auth_code else None
    tx.updated_at = now

    if provider_status == "AUTHORIZED" and response_code == 0:
        tx.status = TX_AUTHORIZED
        session.commit()
        log_event(logging.INFO, "billing.payment.authorized", operation="upgrade_return", outcome="RESULT")
        applied = apply_authorized_upgrade(session, tx, now=now)
        final_status = "applied" if applied else "reconciliation_required"
        return RedirectResponse(
            f"/app?billing_status={final_status}&order={quote(tx.buy_order, safe='')}",
            status_code=303,
            headers={"Cache-Control": "no-store"},
        )

    tx.status = TX_REJECTED
    tx.failure_reason = f"Transacción no autorizada ({provider_status}, código {response_code})"
    session.add(
        UserAuditEvent(
            id=uuid4(),
            actor_user_id=tx.user_id,
            target_user_id=tx.user_id,
            action="billing_payment_rejected",
            details={
                "organization_id": str(tx.organization_id),
                "transaction_id": str(tx.id),
                "buy_order": tx.buy_order,
                "provider_status": provider_status,
                "response_code": tx.response_code,
                "is_sandbox": tx.is_sandbox,
            },
            created_at=now,
        )
    )
    session.commit()
    log_event(logging.INFO, "billing.payment.rejected", operation="upgrade_return", outcome="RESULT")
    return RedirectResponse(
        f"/app?billing_status=rejected&order={quote(tx.buy_order, safe='')}",
        status_code=303,
        headers={"Cache-Control": "no-store"},
    )


@router.get("/api/v1/billing/upgrades/return", operation_id="billing_premium_upgrade_return_get")
async def premium_upgrade_return(request: Request, session: Session = Depends(get_db_session)):
    return await _premium_upgrade_return(request, session)


@router.post("/api/v1/billing/upgrades/return", operation_id="billing_premium_upgrade_return_post")
async def premium_upgrade_return_post(request: Request, session: Session = Depends(get_db_session)):
    return await _premium_upgrade_return(request, session)


@router.get("/api/v1/billing/transactions")
def list_organization_billing_transactions(
    limit: int = Query(default=20, ge=1, le=100),
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db_session),
):
    """List upgrade payment transactions scoped strictly to the owner's organization."""
    from securecode.api.app import _require_organization_owner

    _require_organization_owner(session, user)
    organization_id = get_owner_organization_id(session, user.id)
    if organization_id is None:
        return []
    rows = (
        session.query(SubscriptionPaymentTransaction)
        .filter(SubscriptionPaymentTransaction.organization_id == organization_id)
        .order_by(SubscriptionPaymentTransaction.created_at.desc())
        .limit(limit)
        .all()
    )
    return [serialize_transaction(row) for row in rows]


@router.post("/api/v1/billing/transactions/{transaction_id}/reconcile")
def reconcile_billing_transaction(
    transaction_id: UUID,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db_session),
):
    """Safely reconcile an authorized or pending transaction without re-charging."""
    from securecode.api.app import _require_organization_owner

    tx = (
        session.query(SubscriptionPaymentTransaction)
        .filter(SubscriptionPaymentTransaction.id == transaction_id)
        .first()
    )
    if tx is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Transacción no encontrada")

    if not is_platform_admin(getattr(user, "role", None)):
        _require_organization_owner(session, user)
        organization_id = get_owner_organization_id(session, user.id)
        if organization_id is None or tx.organization_id != organization_id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Transacción no encontrada")

    try:
        updated = reconcile_transaction(session, tx, _transaction().status)
    except BillingRuleError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return updated


@router.get("/api/v1/admin/billing/transactions")
def list_admin_billing_transactions(
    limit: int = Query(default=50, ge=1, le=200),
    _admin: User = Depends(require_platform_admin),
    session: Session = Depends(get_db_session),
):
    """Platform-admin audit view of upgrade transactions, clearly tagged as Sandbox."""
    rows = (
        session.query(SubscriptionPaymentTransaction)
        .order_by(SubscriptionPaymentTransaction.created_at.desc())
        .limit(limit)
        .all()
    )
    return [serialize_transaction(row) for row in rows]
