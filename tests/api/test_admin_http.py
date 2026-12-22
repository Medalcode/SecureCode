import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from securecode.adapters.postgres.models import Base, EnterpriseTrial, Organization, User, UserSubscription
from securecode.api.app import app
from securecode.api.dependencies import get_db_session
from securecode.api.security import hash_password
from tests.conftest import issue_access_token
PWD_STRONG_2026 = secrets.token_urlsafe(16) + 'Aa1!'

PWD_ADMINPASSWORD_2026 = secrets.token_urlsafe(16) + 'Aa1!'
PWD_ANALYSTPASSWORD_2026 = secrets.token_urlsafe(16) + 'Aa1!'
PWD_AUDITORPASSWORD_2026 = secrets.token_urlsafe(16) + 'Aa1!'
PWD_LEGACYAUDITORPASSWORD_2026 = secrets.token_urlsafe(16) + 'Aa1!'
PWD_OWNERPASSWORD_2026 = secrets.token_urlsafe(16) + 'Aa1!'



@pytest.fixture
def admin_client(monkeypatch):
    monkeypatch.setenv("JWT_SECRET_KEY", secrets.token_urlsafe(48))
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    admin = User(
        id=uuid4(), username="admin@example.com", password_hash=hash_password(PWD_ADMINPASSWORD_2026),
        active=True, role="platform_admin", created_at=datetime.now(UTC),
    )
    session.add(admin)
    session.commit()
    app.dependency_overrides[get_db_session] = lambda: session
    try:
        yield TestClient(app), {"Authorization": f"Bearer {issue_access_token(session, admin.id)}"}
    finally:
        app.dependency_overrides.clear()
        session.close()
        engine.dispose()


def test_admin_user_crud_runs_through_http_contract(admin_client):
    client, headers = admin_client
    create = client.post("/api/v1/admin/users", headers=headers, json={
        "username": "auditor.http@example.com",
        "password": PWD_AUDITORPASSWORD_2026,
        "role": "platform_admin",
    })
    assert create.status_code == 201
    user_id = create.json()["id"]

    listing = client.get("/api/v1/admin/users", headers=headers)
    assert listing.status_code == 200
    assert any(item["id"] == user_id and item["role"] == "platform_admin" for item in listing.json())

    updated = client.patch(f"/api/v1/admin/users/{user_id}", headers=headers, json={"active": False})
    assert updated.status_code == 200
    assert updated.json()["active"] is False

    duplicate = client.post("/api/v1/admin/users", headers=headers, json={
        "username": "auditor.http@example.com", "password": PWD_AUDITORPASSWORD_2026, "role": "platform_admin",
    })
    assert duplicate.status_code == 409


def test_admin_listing_normalizes_legacy_roles_without_failing(admin_client):
    """Production data can contain labels from before ORG-001.

    The administration page must still load while the database backfill is
    completed; only explicit historic aliases may be translated.
    """
    client, headers = admin_client
    session = app.dependency_overrides[get_db_session]()
    legacy_auditor = User(
        id=uuid4(),
        username="legacy.auditor@example.com",
        password_hash=hash_password(PWD_LEGACYAUDITORPASSWORD_2026),
        active=True,
        role="auditor",
        created_at=datetime.now(UTC),
    )
    session.add(legacy_auditor)
    session.commit()

    listing = client.get("/api/v1/admin/users", headers=headers)

    assert listing.status_code == 200
    legacy_entry = next(item for item in listing.json() if item["id"] == str(legacy_auditor.id))
    assert legacy_entry["role"] == "analyst"


def test_admin_user_crud_enforces_jwt_and_password_policy(admin_client):
    client, headers = admin_client
    assert client.get("/api/v1/admin/users").status_code == 401

    weak = client.post("/api/v1/admin/users", headers=headers, json={
        "username": "weak@example.com", "password": "onlylowercase12", "role": "platform_admin",
    })
    assert weak.status_code == 422


def test_admin_finance_never_converts_entitlements_into_revenue(admin_client):
    client, headers = admin_client
    response = client.get("/api/v1/admin/finance", headers=headers)
    assert response.status_code == 200
    payload = response.json()
    assert payload["data_source"] == "not_connected"
    assert payload["confirmed_revenue_clp"] is None
    assert payload["operating_costs_clp"] is None
    assert payload["net_profit_clp"] is None
    exported = client.get("/api/v1/admin/finance/export", headers=headers)
    assert exported.status_code == 200
    assert exported.headers["content-type"].startswith("text/csv")


def test_finance_shows_expired_current_and_trials_without_treating_them_as_revenue(admin_client):
    client, headers = admin_client
    session = app.dependency_overrides[get_db_session]()
    now = datetime.now(UTC)
    for i, (start, end) in enumerate(((now - timedelta(days=60), now - timedelta(days=30)), (now - timedelta(days=1), now + timedelta(days=5)))):
        user = User(id=uuid4(), username=f'finance{i}@example.test', password_hash='test', active=True, role='analyst', created_at=now)
        session.add(user)
        session.add(UserSubscription(user_id=user.id, plan_id='pro', started_at=start, expires_at=end, last_changed_at=start))
    org = Organization(id=uuid4(), name='Finance Trial', created_at=now)
    session.add(org)
    session.add(EnterpriseTrial(id=uuid4(), organization_id=org.id, starts_at=now - timedelta(days=40), expires_at=now - timedelta(days=26), created_at=now - timedelta(days=40)))
    session.commit()
    response = client.get('/api/v1/admin/finance', headers=headers)
    assert response.status_code == 200
    payload = response.json()
    rows = {(row['record_type'], row['plan_id'], row['status']): row['count'] for row in payload['entitlement_summary']}
    assert rows == {('subscription', 'pro', 'expired'): 1, ('subscription', 'pro', 'active'): 1, ('trial', 'enterprise_trial', 'expired'): 1}
    assert payload['confirmed_revenue_clp'] is None
    filtered = client.get('/api/v1/admin/finance', headers=headers, params={'period_start': (now - timedelta(days=2)).date().isoformat()}).json()
    assert [(row['record_type'], row['status'], row['count']) for row in filtered['entitlement_summary']] == [('subscription', 'active', 1)]
    csv = client.get('/api/v1/admin/finance/export', headers=headers).text
    assert 'enterprise_trial' in csv and 'expired' in csv and 'non_billable' in csv
    assert client.get('/api/v1/admin/finance', headers=headers, params={'period_start': '2030-01-01', 'period_end': '2020-01-01'}).status_code == 422


def test_admin_finance_requires_platform_admin(admin_client):
    client, _ = admin_client
    registration = client.post("/api/v1/auth/register", json={
        "organization_name": "Finance RBAC", "username": "owner.finance@example.com",
        "password": PWD_OWNERPASSWORD_2026, "password_confirmation": PWD_OWNERPASSWORD_2026,
        "accepted_document_package_id": "SECURECODE-ONBOARDING",
        "accepted_document_package_version": "2026-11-28.1",
        "accepted_document_package_sha256": "cec7f0659166d7c3a573296ac03ab8101a1e7f8e9660ed13877b12228cfa9c58",
        "acceptance_confirmed": True,
    })
    assert registration.status_code == 201
    login = client.post("/api/v1/auth/token", data={"username": "owner.finance@example.com", "password": PWD_OWNERPASSWORD_2026})
    assert client.get("/api/v1/admin/finance", headers={"Authorization": f"Bearer {login.json()['access_token']}"}).status_code == 403


def test_archived_account_is_recoverable_but_not_automatically_active(admin_client):
    client, headers = admin_client
    created = client.post('/api/v1/admin/users', headers=headers, json={'username': 'archive@example.com', 'password': PWD_STRONG_2026, 'role': 'platform_admin'})
    user_id = created.json()['id']
    session = app.dependency_overrides[get_db_session]()
    archived_headers = {'Authorization': f'Bearer {issue_access_token(session, UUID(user_id))}'}
    assert client.get('/api/v1/auth/me', headers=archived_headers).status_code == 200
    archived = client.post(f'/api/v1/admin/users/{user_id}/archive', headers=headers)
    assert archived.status_code == 200
    assert archived.json()['deleted_at'] is not None and archived.json()['active'] is False
    assert client.get('/api/v1/auth/me', headers=archived_headers).status_code == 401
    assert any(event['action'] == 'account_archived' for event in client.get('/api/v1/admin/user-audit-events', headers=headers).json())
    assert client.patch(f'/api/v1/admin/users/{user_id}', headers=headers, json={'active': True}).status_code == 409
    restored = client.post(f'/api/v1/admin/users/{user_id}/unarchive', headers=headers)
    assert restored.status_code == 200
    assert restored.json()['deleted_at'] is None and restored.json()['active'] is False
    assert client.post(f'/api/v1/admin/users/{user_id}/archive').status_code == 401


def test_admin_cannot_archive_own_account(admin_client):
    client, headers = admin_client
    own_id = client.get('/api/v1/admin/users', headers=headers).json()[0]['id']
    assert client.post(f'/api/v1/admin/users/{own_id}/archive', headers=headers).status_code == 400


def test_platform_admin_cannot_provision_customer_users_through_internal_crud(admin_client):
    client, admin_headers = admin_client
    created = client.post("/api/v1/admin/users", headers=admin_headers, json={
        "username": "customer.contract@example.com",
        "password": PWD_AUDITORPASSWORD_2026,
        "role": "analyst",
    })
    assert created.status_code == 422


def test_organization_owner_controls_customer_finops_subscription_and_repository_scope(admin_client):
    client, _ = admin_client
    registration = client.post("/api/v1/auth/register", json={
        "organization_name": "Contract Example",
        "username": "owner.contract@example.com",
        "password": PWD_OWNERPASSWORD_2026,
        "password_confirmation": PWD_OWNERPASSWORD_2026,
        "accepted_document_package_id": "SECURECODE-ONBOARDING",
        "accepted_document_package_version": "2026-11-28.1",
        "accepted_document_package_sha256": "cec7f0659166d7c3a573296ac03ab8101a1e7f8e9660ed13877b12228cfa9c58",
        "acceptance_confirmed": True,
    })
    assert registration.status_code == 201
    login = client.post("/api/v1/auth/token", data={
        "username": "owner.contract@example.com", "password": PWD_OWNERPASSWORD_2026,
    })
    assert login.status_code == 200
    owner_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    admin_id = client.get('/api/v1/admin/users', headers=admin_client[1]).json()[0]['id']
    assert client.post(f'/api/v1/admin/users/{admin_id}/archive', headers=owner_headers).status_code == 403
    assert client.post(f'/api/v1/admin/users/{admin_id}/unarchive', headers=owner_headers).status_code == 403
    analyst = client.post("/api/v1/organization/members", headers=owner_headers, json={
        "username": "analyst.contract@example.com", "password": PWD_ANALYSTPASSWORD_2026,
    })
    assert analyst.status_code == 201
    analyst_id = analyst.json()["id"]
    session = app.dependency_overrides[get_db_session]()
    analyst_headers = {"Authorization": f"Bearer {issue_access_token(session, UUID(analyst_id))}"}
    for path in ('/api/v1/admin/finance', '/api/v1/admin/finance/export'):
        assert client.get(path, headers=owner_headers).status_code == 403
        assert client.get(path, headers=analyst_headers).status_code == 403
        assert client.get(path).status_code == 401
    assert client.post(f'/api/v1/admin/users/{admin_id}/archive', headers=analyst_headers).status_code == 403
    assert client.post(f'/api/v1/admin/users/{admin_id}/unarchive', headers=analyst_headers).status_code == 403
    owner_id = session.query(User).filter(User.username == 'owner.contract@example.com').one().id
    assert client.post(f'/api/v1/admin/users/{owner_id}/archive', headers=admin_client[1]).status_code == 409

    settings = client.patch("/api/v1/settings", headers=analyst_headers, json={
        "default_repository": "Medalcode/SecureCode-Ground-Truth",
        "default_branch": "main",
        "theme": "dark",
    })
    assert settings.status_code == 200
    assert settings.json()["default_repository"] == "Medalcode/SecureCode-Ground-Truth"

    assert client.patch("/api/v1/finops", headers=analyst_headers, json={
        "budget_clp": 200, "alert_threshold_pct": 80, "alert_enabled": True,
    }).status_code == 403
    finops = client.patch("/api/v1/finops", headers=owner_headers, json={
        "budget_clp": 200, "alert_threshold_pct": 80, "alert_enabled": True,
    })
    assert finops.status_code == 200
    assert finops.json()["budget_clp"] == 200
    assert finops.json()["billing_data_state"] == "not_connected"

    subscription = client.get("/api/v1/subscription", headers=owner_headers)
    assert subscription.status_code == 200
    assert subscription.json()["billing_mode"] == "demo_non_billable"
    assert client.patch("/api/v1/subscription", headers=owner_headers, json={
        "plan_id": "premium", "confirmation": False,
    }).status_code == 422

    authorization = client.post("/api/v1/organization/repository-authorizations", headers=owner_headers, json={
        "user_id": analyst_id, "repository": "Medalcode/SecureCode-Ground-Truth",
    })
    assert authorization.status_code == 201
    assert authorization.json()["repository"] == "medalcode/securecode-ground-truth"

    revoked = client.patch(
        f"/api/v1/organization/repository-authorizations/{authorization.json()['id']}",
        headers=owner_headers,
        json={"active": False},
    )
    assert revoked.status_code == 200
    assert revoked.json()["active"] is False