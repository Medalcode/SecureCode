from __future__ import annotations

from unittest.mock import MagicMock, patch
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from securecode.adapters.postgres.models import (
    Base,
    Organization,
    OrganizationMembership,
    SubscriptionEvent,
    SubscriptionPaymentTransaction,
    User,
    UserAuditEvent,
    UserSubscription,
)
from securecode.api.app import app
from securecode.api.dependencies import get_db_session
from securecode.api.security import hash_password
from securecode.api.webpay_sandbox import WEBPAY_URL
from securecode.application.subscription_upgrade import (
    TX_APPLIED,
    TX_CANCELLED,
    TX_PENDING_PAYMENT,
    TX_RECONCILIATION_REQUIRED,
    TX_REJECTED,
    apply_authorized_upgrade,
)
from securecode.domain.roles import ANALYST, ORGANIZATION_OWNER, PLATFORM_ADMIN
from tests.conftest import issue_access_token


def _make_session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autocommit=False, autoflush=False)()


def _seed_org_user(session, username: str, role: str, org_name: str | None = None):
    user = User(
        id=uuid4(),
        username=username,
        password_hash=hash_password("StrongPass!123"),
        active=True,
        role=role,
    )
    session.add(user)
    org = None
    if org_name:
        org = Organization(id=uuid4(), name=org_name)
        session.add(org)
        session.flush()
        session.add(
            OrganizationMembership(
                id=uuid4(),
                organization_id=org.id,
                user_id=user.id,
                role=role,
            )
        )
    session.commit()
    token = issue_access_token(session, user.id)
    return user, org, {"Authorization": f"Bearer {token}", "Origin": "http://testserver"}


def test_full_pro_to_premium_upgrade_lifecycle_and_security(monkeypatch):
    monkeypatch.setenv("WEBPAY_SANDBOX_ENABLED", "true")
    session = _make_session()
    app.dependency_overrides[get_db_session] = lambda: session

    owner_a, org_a, headers_a = _seed_org_user(session, "owner-a@sc.cl", ORGANIZATION_OWNER, "Org A")
    owner_b, _org_b, headers_b = _seed_org_user(session, "owner-b@sc.cl", ORGANIZATION_OWNER, "Org B")
    _analyst, _org_c, headers_analyst = _seed_org_user(session, "analyst@sc.cl", ANALYST, "Org C")
    _admin, _org_d, headers_admin = _seed_org_user(session, "admin@sc.cl", PLATFORM_ADMIN, None)

    fake_tbk = MagicMock()
    created_state: dict[str, str | int] = {}

    def fake_create(order, session_id, amount, return_url):
        created_state.update(buy_order=order, session_id=session_id, amount=amount, return_url=return_url)
        return {"url": WEBPAY_URL, "token": "tok1234567890"}

    fake_tbk.create.side_effect = fake_create
    fake_tbk.commit.return_value = {}
    fake_tbk.status.side_effect = lambda _tok: {
        "buy_order": created_state["buy_order"],
        "session_id": created_state["session_id"],
        "amount": created_state["amount"],
        "status": "AUTHORIZED",
        "response_code": 0,
        "authorization_code": "123456",
    }

    with patch("securecode.api.webpay_sandbox._transaction", return_value=fake_tbk):
        client = TestClient(app)

        # Analyst cannot start upgrade
        assert client.post("/api/v1/billing/upgrades/premium", headers=headers_analyst).status_code == 403

        # Owner A starts upgrade (server resolves price 375064 CLP)
        start = client.post("/api/v1/billing/upgrades/premium", headers=headers_a)
        assert start.status_code == 200, start.text
        data = start.json()
        assert data["amount_clp"] == 375064
        assert data["from_plan_id"] == "pro"
        assert data["to_plan_id"] == "premium"
        assert data["is_sandbox"] is True
        assert data["url"] == WEBPAY_URL
        tx_id = data["transaction_id"]

        # Multi-tenant isolation: Owner B cannot see or reconcile Org A's transaction
        assert client.get("/api/v1/billing/transactions", headers=headers_b).json() == []
        assert client.post(f"/api/v1/billing/transactions/{tx_id}/reconcile", headers=headers_b).status_code == 404

        # Webpay return authorizes and applies Premium atomically
        ret = client.post(
            "/api/v1/billing/upgrades/return",
            data={"token_ws": "tok1234567890"},
            follow_redirects=False,
        )
        assert ret.status_code == 303
        assert "billing_status=applied" in ret.headers["location"]

        # Duplicate callback is idempotent
        ret_dup = client.post(
            "/api/v1/billing/upgrades/return",
            data={"token_ws": "tok1234567890"},
            follow_redirects=False,
        )
        assert ret_dup.status_code == 303
        assert "billing_status=applied" in ret_dup.headers["location"]

        # Verify subscription updated, event & audit recorded
        sub = session.query(UserSubscription).filter_by(user_id=owner_a.id).one()
        assert sub.plan_id == "premium"
        tx = session.query(SubscriptionPaymentTransaction).filter_by(id=uuid4() if False else sub.user_id and __import__("uuid").UUID(tx_id)).one()
        assert tx.status == TX_APPLIED
        assert tx.authorization_code == "123456"
        assert session.query(SubscriptionEvent).filter_by(user_id=owner_a.id, new_plan_id="premium").count() == 1
        assert session.query(UserAuditEvent).filter_by(action="subscription_upgraded_webpay_sandbox").count() == 1

        # Already Premium -> cannot start another upgrade
        assert client.post("/api/v1/billing/upgrades/premium", headers=headers_a).status_code == 409

        # Owner A sees own transaction; Admin sees all with is_sandbox=True
        owner_txs = client.get("/api/v1/billing/transactions", headers=headers_a).json()
        assert len(owner_txs) == 1
        assert owner_txs[0]["organization_id"] == str(org_a.id)
        admin_txs = client.get("/api/v1/admin/billing/transactions", headers=headers_admin).json()
        assert len(admin_txs) == 1
        assert admin_txs[0]["is_sandbox"] is True


def test_rejected_and_cancelled_payments_keep_pro(monkeypatch):
    monkeypatch.setenv("WEBPAY_SANDBOX_ENABLED", "true")
    session = _make_session()
    app.dependency_overrides[get_db_session] = lambda: session
    owner, _org, headers = _seed_org_user(session, "owner-rej@sc.cl", ORGANIZATION_OWNER, "Org Rej")

    fake_tbk = MagicMock()
    tx_state: dict[str, str | int] = {}

    def fake_create(order, session_id, amount, return_url):
        tx_state.update(buy_order=order, session_id=session_id, amount=amount)
        return {"url": WEBPAY_URL, "token": "tokrej12345"}

    fake_tbk.create.side_effect = fake_create
    fake_tbk.commit.return_value = {}
    fake_tbk.status.side_effect = lambda _tok: {
        "buy_order": tx_state["buy_order"],
        "session_id": tx_state["session_id"],
        "amount": tx_state["amount"],
        "status": "FAILED",
        "response_code": -1,
    }

    with patch("securecode.api.webpay_sandbox._transaction", return_value=fake_tbk):
        client = TestClient(app)
        start = client.post("/api/v1/billing/upgrades/premium", headers=headers)
        assert start.status_code == 200
        ret = client.post("/api/v1/billing/upgrades/return", data={"token_ws": "tokrej12345"}, follow_redirects=False)
        assert ret.status_code == 303
        assert "billing_status=rejected" in ret.headers["location"]

        sub = session.query(UserSubscription).filter_by(user_id=owner.id).one()
        assert sub.plan_id == "pro"
        tx = session.query(SubscriptionPaymentTransaction).filter_by(provider_token="tokrej12345").one()
        assert tx.status == TX_REJECTED

        # Cancelled payment via missing token_ws + TBK_ORDEN_COMPRA
        fake_tbk.create.side_effect = lambda order, sid, amt, ret_url: {"url": WEBPAY_URL, "token": "tokcancel99"}
        start2 = client.post("/api/v1/billing/upgrades/premium", headers=headers)
        assert start2.status_code == 200
        buy_order_2 = start2.json()["buy_order"]
        ret_cancel = client.post(
            "/api/v1/billing/upgrades/return",
            data={"TBK_ORDEN_COMPRA": buy_order_2},
            follow_redirects=False,
        )
        assert ret_cancel.status_code == 303
        assert "billing_status=cancelled" in ret_cancel.headers["location"]
        tx2 = session.query(SubscriptionPaymentTransaction).filter_by(buy_order=buy_order_2).one()
        assert tx2.status == TX_CANCELLED
        assert session.query(UserSubscription).filter_by(user_id=owner.id).one().plan_id == "pro"


def test_reconciliation_recovers_after_persistence_failure(monkeypatch):
    session = _make_session()
    owner, org, _headers = _seed_org_user(session, "owner-rec@sc.cl", ORGANIZATION_OWNER, "Org Rec")
    tx = SubscriptionPaymentTransaction(
        id=uuid4(),
        organization_id=org.id,
        user_id=owner.id,
        from_plan_id="pro",
        to_plan_id="premium",
        amount_clp=375064,
        buy_order="SCURECON01",
        session_id="SESSRECON01",
        provider_token="tokrecon01",
        status=TX_RECONCILIATION_REQUIRED,
        response_code=0,
        provider_status="AUTHORIZED",
    )
    session.add(tx)
    session.commit()

    assert apply_authorized_upgrade(session, tx) is True
    session.refresh(tx)
    assert tx.status == TX_APPLIED
    assert session.query(UserSubscription).filter_by(user_id=owner.id).one().plan_id == "premium"
