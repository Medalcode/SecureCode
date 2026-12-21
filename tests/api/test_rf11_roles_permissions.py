import os
from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from securecode.adapters.postgres.models import Base, EvaluationRecord, EvidenceRecord, OrganizationMembership, User
from securecode.api.app import app
from securecode.api.dependencies import get_db_session
from securecode.api.security import hash_password
from tests.conftest import generated_password, issue_access_token

PLATFORM_PASSWORD = generated_password('Platform')
OWNER_PASSWORD = generated_password('Owner')
VIEWER_PASSWORD = generated_password('Viewer')
ADMIN_PASSWORD = generated_password('Admin')
ANALYST_PASSWORD = generated_password('Analyst')


def _login(client, username, password):
    r = client.post("/api/v1/auth/token", data={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _setup(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    platform = User(id=uuid4(), username="platform@example.com", password_hash=hash_password(PLATFORM_PASSWORD), active=True, role="platform_admin", created_at=datetime.now(UTC), updated_at=datetime.now(UTC))
    session.add(platform)
    session.commit()
    app.dependency_overrides[get_db_session] = lambda: session
    client = TestClient(app)
    return client, session, platform


def _register_owner(client, org, username):
    r = client.post("/api/v1/auth/register", json={
        "organization_name": org, "username": username,
        "password": OWNER_PASSWORD, "password_confirmation": OWNER_PASSWORD,
        "accepted_document_package_id": "SECURECODE-ONBOARDING", "accepted_document_package_version": "2026-11-28.1", "accepted_document_package_sha256": "cec7f0659166d7c3a573296ac03ab8101a1e7f8e9660ed13877b12228cfa9c58", "acceptance_confirmed": True,
    })
    assert r.status_code == 201, r.text
    return r.json()


def test_viewer_is_read_only_and_scoped_to_org(monkeypatch):
    client, session, _ = _setup(monkeypatch)
    try:
        _register_owner(client, "Acme", "owner@acme.test")
        _register_owner(client, "Beta", "owner@beta.test")
        owner_a = _login(client, "owner@acme.test", OWNER_PASSWORD)

        created = client.post("/api/v1/organization/members", headers=owner_a, json={"username": "viewer@acme.test", "password": VIEWER_PASSWORD, "role": "viewer"})
        assert created.status_code == 201, created.text
        assert created.json()["role"] == "viewer"

        viewer = _login(client, "viewer@acme.test", VIEWER_PASSWORD)
        assert client.get("/api/v1/organization/members", headers=viewer).status_code == 403
        assert client.get("/api/v1/organization/repository-authorizations", headers=viewer).status_code == 403
        assert client.get("/api/v1/evaluations/history", headers=viewer).status_code == 200
        assert client.get("/api/v1/management-report", headers=viewer).status_code == 403
        assert client.get("/api/v1/finops", headers=viewer).status_code == 403
        assert client.get("/api/v1/subscription", headers=viewer).status_code == 403
        assert client.get("/api/v1/subscription/history", headers=viewer).status_code == 403
        assert client.get("/api/v1/enterprise-trial", headers=viewer).status_code == 403
        assert client.patch("/api/v1/settings", headers=viewer, json={"theme": "dark"}).status_code == 403
        assert client.post("/api/v1/organization/members", headers=viewer, json={"username": "x@acme.test", "password": ANALYST_PASSWORD, "role": "analyst"}).status_code == 403
        assert client.post("/api/v1/organization/repository-authorizations", headers=viewer, json={"user_id": created.json()["id"], "repository": "acme/repo"}).status_code == 403
        assert client.patch("/api/v1/finops", headers=viewer, json={"budget_clp": 100, "alert_threshold_pct": 80, "alert_enabled": True}).status_code == 403
        assert client.patch("/api/v1/subscription", headers=viewer, json={"plan_id": "pro", "confirmation": True}).status_code == 403
        assert client.get("/api/v1/admin/users", headers=viewer).status_code == 403

        beta_owner = session.query(User).filter(User.username == "owner@beta.test").one()
        ev = EvidenceRecord(id=uuid4(), control_id="GH-001", evidence_hash="b"*64, raw_evidence={}, collected_at=datetime.now(UTC))
        session.add(ev)
        foreign_id = uuid4()
        session.add(EvaluationRecord(id=foreign_id, control_id="GH-001", rule_id="GH-001-R1", rule_version=1, status="PASS", source_type="github", source_repository="beta/repo", source_branch="main", evidence_id=ev.id, evaluated_at=datetime.now(UTC), requested_by_user_id=beta_owner.id))
        session.commit()
        history = client.get("/api/v1/evaluations/history", headers=viewer).json()["evaluations"]
        assert all(item["repository"] != "beta/repo" for item in history)
        assert client.get(f'/api/v1/evaluations/{foreign_id}', headers=viewer).status_code == 404
        assert client.get(f'/api/v1/evaluations/{foreign_id}/report.pdf', headers=viewer).status_code == 404
        membership = session.query(OrganizationMembership).filter(OrganizationMembership.user_id == UUID(created.json()['id'])).one()
        membership.role = 'analyst'
        session.commit()
        assert client.get('/api/v1/evaluations/history', headers=viewer).status_code == 403
    finally:
        app.dependency_overrides.clear()


def test_org_admin_can_manage_members_but_not_subscription_or_platform(monkeypatch):
    client, session, _ = _setup(monkeypatch)
    try:
        _register_owner(client, "Acme", "owner@acme.test")
        owner_a = _login(client, "owner@acme.test", OWNER_PASSWORD)
        created = client.post("/api/v1/organization/members", headers=owner_a, json={"username": "admin@acme.test", "password": ADMIN_PASSWORD, "role": "organization_admin"})
        assert created.status_code == 201, created.text
        assert created.json()["role"] == "organization_admin"

        org_admin = _login(client, "admin@acme.test", ADMIN_PASSWORD)
        assert client.post('/api/v1/organization/repository-authorizations', headers=org_admin, json={
            'user_id': created.json()['id'], 'repository': 'acme/self'}).status_code == 403
        analyst = client.post("/api/v1/organization/members", headers=org_admin, json={"username": "analyst@acme.test", "password": ANALYST_PASSWORD, "role": "analyst"})
        assert analyst.status_code == 201
        authz = client.post("/api/v1/organization/repository-authorizations", headers=org_admin, json={"user_id": analyst.json()["id"], "repository": "acme/repo"})
        assert authz.status_code == 201
        inconsistent = session.query(OrganizationMembership).filter(OrganizationMembership.user_id == UUID(analyst.json()['id'])).one()
        inconsistent.role = 'organization_owner'
        session.commit()
        assert client.patch(f"/api/v1/organization/members/{analyst.json()['id']}", headers=org_admin, json={'active': False}).status_code == 409
        assert client.post('/api/v1/organization/repository-authorizations', headers=org_admin, json={
            'user_id': analyst.json()['id'], 'repository': 'acme/other'}).status_code == 409
        assert client.patch(f"/api/v1/organization/repository-authorizations/{authz.json()['id']}", headers=org_admin, json={'active': False}).status_code == 409
        inconsistent.role = 'analyst'
        session.commit()
        assert client.get("/api/v1/management-report", headers=org_admin).status_code == 403
        assert client.get("/api/v1/finops", headers=org_admin).status_code == 403
        assert client.get("/api/v1/subscription", headers=org_admin).status_code == 403
        assert client.patch("/api/v1/subscription", headers=org_admin, json={"plan_id": "pro", "confirmation": True}).status_code == 403
        assert client.post("/api/v1/enterprise-trial", headers=org_admin, json={"confirmation": True}).status_code == 403
        assert client.get("/api/v1/admin/users", headers=org_admin).status_code == 403
        bad = client.post("/api/v1/organization/members", headers=org_admin, json={"username": "x@acme.test", "password": ANALYST_PASSWORD, "role": "platform_admin"})
        assert bad.status_code in (403, 422)
        # org admin cannot modify owner
        owner_row = [m for m in client.get('/api/v1/organization/members', headers=owner_a).json() if m['role']=='organization_owner'][0]
        r = client.patch(f"/api/v1/organization/members/{owner_row['id']}", headers=org_admin, json={"active": False})
        assert r.status_code == 403
        # cannot create another org admin (owner-only)
        r2 = client.post('/api/v1/organization/members', headers=org_admin, json={"username":"admin2@acme.test","password":ADMIN_PASSWORD,"role":"organization_admin"})
        assert r2.status_code == 403
    finally:
        app.dependency_overrides.clear()


def test_viewer_cannot_execute_evaluations_and_cross_org_denied(monkeypatch):
    client, session, _ = _setup(monkeypatch)
    try:
        _register_owner(client, "Acme", "owner@acme.test")
        _register_owner(client, "Beta", "owner@beta.test")
        owner_a = _login(client, "owner@acme.test", OWNER_PASSWORD)
        owner_b = _login(client, "owner@beta.test", OWNER_PASSWORD)
        created = client.post("/api/v1/organization/members", headers=owner_a, json={"username":"viewer@acme.test","password":VIEWER_PASSWORD,"role":"viewer"})
        assert created.status_code == 201
        viewer = _login(client, "viewer@acme.test", VIEWER_PASSWORD)
        # cannot execute evaluations
        for path in ('/api/v1/evaluations/gh-001', '/api/v1/evaluations/gh-002', '/api/v2/evaluations/gh-002', '/api/v1/evaluations/gh-003'):
            r = client.post(path, headers=viewer, json={"owner":"acme","repository":"repo","branch":"main"})
            assert r.status_code == 403, path
        assert client.get('/api/v1/github/repositories/acme/repo/branches', headers=viewer).status_code == 403
        # cannot read beta report/members by being in other org context (no endpoint allows cross-org id); beta owner cannot see acme
        beta_members = client.get('/api/v1/organization/members', headers=owner_b).json()
        assert all(m['username'] != 'viewer@acme.test' for m in beta_members)
        # viewer cannot patch own role via org endpoint
        r2 = client.patch(f"/api/v1/organization/members/{created.json()['id']}", headers=viewer, json={"active": True})
        assert r2.status_code == 403
    finally:
        app.dependency_overrides.clear()


def test_viewer_can_be_created_when_analyst_seats_are_full(monkeypatch):
    client, session, _ = _setup(monkeypatch)
    try:
        _register_owner(client, 'Acme', 'owner@acme.test')
        headers = _login(client, 'owner@acme.test', OWNER_PASSWORD)
        analyst_ids = []
        for i in range(3):
            response = client.post('/api/v1/organization/members', headers=headers, json={
                'username': f'analyst{i}@acme.test', 'password': ANALYST_PASSWORD, 'role': 'analyst'})
            assert response.status_code == 201
            analyst_ids.append(response.json()['id'])
        viewer = client.post('/api/v1/organization/members', headers=headers, json={
            'username': 'reader@acme.test', 'password': VIEWER_PASSWORD, 'role': 'viewer'})
        assert viewer.status_code == 201
        assert client.get('/api/v1/organization/analyst-entitlements', headers=headers).json()['active_analysts'] == 3
        assert client.patch(f'/api/v1/organization/members/{analyst_ids[0]}', headers=headers, json={'active': False}).status_code == 200
        replacement = client.post('/api/v1/organization/members', headers=headers, json={
            'username': 'replacement@acme.test', 'password': ANALYST_PASSWORD, 'role': 'analyst'})
        assert replacement.status_code == 201
        assert client.patch(f'/api/v1/organization/members/{analyst_ids[0]}', headers=headers, json={'active': True}).status_code == 409
    finally:
        app.dependency_overrides.clear()
