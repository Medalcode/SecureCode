"""Webpay Plus integration environment only; never handles card details."""
import hashlib
import hmac
import os
import re
import time
from uuid import UUID, uuid4

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field, StrictInt
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from transbank.common.integration_api_keys import IntegrationApiKeys  # type: ignore[import-untyped]
from transbank.common.integration_commerce_codes import IntegrationCommerceCodes  # type: ignore[import-untyped]
from transbank.common.integration_type import IntegrationType  # type: ignore[import-untyped]
from transbank.common.options import WebpayOptions  # type: ignore[import-untyped]
from transbank.webpay.webpay_plus.transaction import Transaction  # type: ignore[import-untyped]

from securecode.api.dependencies import get_current_user, get_db_session, require_same_origin
from securecode.adapters.postgres.models import User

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


@router.api_route("/api/v1/webpay/sandbox/return", methods=["GET", "POST"])
async def payment_return(request: Request):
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
