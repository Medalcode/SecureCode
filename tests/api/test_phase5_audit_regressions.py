import os
import secrets

os.environ.setdefault("JWT_SECRET_KEY", secrets.token_urlsafe(48))

from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import UniqueConstraint, create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from securecode.adapters.postgres.models import (
    Base,
    Organization,
    OrganizationMembership,
    User,
)
from securecode.api.app import _stored_evidence_hash, app
from securecode.api.dependencies import get_db_session
from securecode.models.gh001 import GH001Evidence
PWD_VIEWER_2026 = secrets.token_urlsafe(16) + 'Aa1!'

PWD_ANALYSTPASSWORD_2026 = secrets.token_urlsafe(16) + 'Aa1!'
PWD_OWNERPASSWORD_2026 = secrets.token_urlsafe(16) + 'Aa1!'



def _headers(client: TestClient, username: str, password: str) -> dict[str, str]:
    response = client.post("/api/v1/auth/token", data={"username": username, "password": password})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _register(client: TestClient, organization: str, username: str) -> None:
    response = client.post("/api/v1/auth/register", json={
        "organization_name": organization,
        "username": username,
        "password": PWD_OWNERPASSWORD_2026,
        "password_confirmation": PWD_OWNERPASSWORD_2026,
        "accepted_document_package_id": "SECURECODE-ONBOARDING",
        "accepted_document_package_version": "2026-11-28.1",
        "accepted_document_package_sha256": "cec7f0659166d7c3a573296ac03ab8101a1e7f8e9660ed13877b12228cfa9c58",
        "acceptance_confirmed": True,
    })
    assert response.status_code == 201


def test_phase5_full_two_organization_flow(monkeypatch):
    monkeypatch.setenv("JWT_SECRET_KEY", secrets.token_urlsafe(48))
    monkeypatch.setattr(
        "securecode.adapters.github.get_gh001_evidence",
        lambda *args, **kwargs: GH001Evidence(required_review_approvals=2, dismiss_stale_reviews=True),
    )
    monkeypatch.setattr(
        "securecode.adapters.github.get_gh002_evidence",
        lambda *args, **kwargs: SimpleNamespace(
            default_branch="main", protection_enabled=True, canonical_hash=lambda: "d" * 64
        ),
    )
    monkeypatch.setattr(
        "securecode.adapters.github.get_gh003_evidence",
        lambda *args, **kwargs: SimpleNamespace(
            branch="main", required_signatures_enabled=False, canonical_hash=lambda: "e" * 64
        ),
    )

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    app.dependency_overrides[get_db_session] = lambda: session
    try:
        client = TestClient(app)
        _register(client, "Audit Alpha", "owner@alpha.test")
        _register(client, "Audit Beta", "owner@beta.test")
        owner_a = _headers(client, "owner@alpha.test", PWD_OWNERPASSWORD_2026)
        owner_b = _headers(client, "owner@beta.test", PWD_OWNERPASSWORD_2026)

        analyst_a = client.post("/api/v1/organization/members", headers=owner_a, json={
            "username": "analyst@alpha.test", "password": PWD_ANALYSTPASSWORD_2026,
        })
        analyst_b = client.post("/api/v1/organization/members", headers=owner_b, json={
            "username": "analyst@beta.test", "password": PWD_ANALYSTPASSWORD_2026,
        })
        assert analyst_a.status_code == analyst_b.status_code == 201
        analyst_a_headers = _headers(client, "analyst@alpha.test", PWD_ANALYSTPASSWORD_2026)
        analyst_b_headers = _headers(client, "analyst@beta.test", PWD_ANALYSTPASSWORD_2026)

        for owner_headers, analyst_id, repository in (
            (owner_a, analyst_a.json()["id"], "alpha/app"),
            (owner_b, analyst_b.json()["id"], "beta/app"),
        ):
            authorization = client.post("/api/v1/organization/repository-authorizations", headers=owner_headers, json={
                "user_id": analyst_id, "repository": repository,
            })
            assert authorization.status_code == 201

        assert client.post("/api/v1/organization/repository-authorizations", headers=owner_a, json={
            "user_id": analyst_b.json()["id"], "repository": "alpha/app",
        }).status_code == 404

        ids: dict[str, str] = {}
        for headers, owner, repository in (
            (analyst_a_headers, "alpha", "alpha/app"),
            (analyst_b_headers, "beta", "beta/app"),
        ):
            gh001 = client.post("/api/v1/evaluations/gh-001", headers=headers, json={
                "owner": owner, "repository": "app", "branch": "main",
            })
            gh002 = client.post("/api/v1/evaluations/gh-002", headers=headers, json={
                "owner": owner, "repository": "app",
            })
            gh003 = client.post("/api/v1/evaluations/gh-003", headers=headers, json={
                "owner": owner, "repository": "app", "branch": "main",
            })
            assert gh001.status_code == gh002.status_code == gh003.status_code == 200
            assert [item.json()["status"] for item in (gh001, gh002, gh003)] == ["PASS", "PASS", "FAIL"]
            for item in (gh001, gh002, gh003):
                payload = item.json()
                assert payload["explanation"]["summary"]["status"] == payload["status"]
                assert payload["explanation"]["normative_traceability"]["correspondence"] == "parcial"
                assert payload["source"]["repository"] == repository
                ids[f"{owner}-{payload['control_id']}"] = payload["evaluation_id"]

        history_a = client.get("/api/v1/evaluations/history", headers=owner_a).json()["evaluations"]
        history_b = client.get("/api/v1/evaluations/history", headers=owner_b).json()["evaluations"]
        assert {item["repository"] for item in history_a} == {"alpha/app"}
        assert {item["repository"] for item in history_b} == {"beta/app"}
        assert len(history_a) == len(history_b) == 3
        filtered = client.get('/api/v1/evaluations/history', headers=owner_a, params={'start': '2000-01-01T00:00:00Z', 'end': '2100-01-01T00:00:00Z'})
        assert filtered.status_code == 200
        assert {item['repository'] for item in filtered.json()['evaluations']} == {'alpha/app'}
        assert client.get('/api/v1/evaluations/history', headers=owner_a, params={'end': '2000-01-01T00:00:00Z'}).json()['evaluations'] == []
        assert client.get('/api/v1/evaluations/history', headers=owner_a, params={'start': '2100-01-01T00:00:00Z', 'end': '2000-01-01T00:00:00Z'}).status_code == 422
        assert client.get('/api/v1/evaluations/history', headers=owner_a, params={'start': '2026-01-01T00:00:00'}).status_code == 422

        evaluation_id = ids["alpha-GH-001"]
        detail = client.get(f"/api/v1/evaluations/{evaluation_id}", headers=owner_a)
        assert detail.status_code == 200
        assert detail.json()["explanation"]["evidence"]["integrity_valid"] is True
        assert client.get(f"/api/v1/evaluations/{evaluation_id}", headers=owner_b).status_code in (403, 404)

        pdf = client.get(f"/api/v1/evaluations/{evaluation_id}/report.pdf", headers=owner_a)
        assert pdf.status_code == 200
        assert pdf.headers["content-type"] == "application/pdf"
        assert pdf.content.startswith(b"%PDF")
        assert "no-store" in pdf.headers["cache-control"]
        assert client.get(f"/api/v1/evaluations/{evaluation_id}/report.pdf", headers=owner_b).status_code in (403, 404)

        viewer = client.post('/api/v1/organization/members', headers=owner_a, json={
            'username': 'viewer@alpha.test', 'password': PWD_VIEWER_2026, 'role': 'viewer'})
        assert viewer.status_code == 201
        viewer_headers = _headers(client, 'viewer@alpha.test', PWD_VIEWER_2026)
        assert client.get(f'/api/v1/evaluations/{evaluation_id}', headers=viewer_headers).status_code == 200
        assert client.get(f'/api/v1/evaluations/{evaluation_id}/report.pdf', headers=viewer_headers).content.startswith(b'%PDF')
        foreign_id = ids['beta-GH-001']
        assert client.get(f'/api/v1/evaluations/{foreign_id}', headers=viewer_headers).status_code == 404
        assert client.get(f'/api/v1/evaluations/{foreign_id}/report.pdf', headers=viewer_headers).status_code == 404

        acceptances_a = client.get("/api/v1/organization/service-acceptances", headers=owner_a)
        acceptances_b = client.get("/api/v1/organization/service-acceptances", headers=owner_b)
        assert acceptances_a.status_code == acceptances_b.status_code == 200
        assert acceptances_a.json()
        assert acceptances_b.json()
        assert {item["document_id"] for item in acceptances_a.json()} == {
            item["document_id"] for item in acceptances_b.json()
        }
    finally:
        app.dependency_overrides.clear()
        session.close()
        engine.dispose()


def test_ambiguous_organization_membership_fails_closed(monkeypatch):
    monkeypatch.setenv("JWT_SECRET_KEY", secrets.token_urlsafe(48))
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    membership_table = OrganizationMembership.__table__
    single_membership_constraints = [
        constraint
        for constraint in list(membership_table.constraints)
        if isinstance(constraint, UniqueConstraint)
        and tuple(column.name for column in constraint.columns) == ("user_id",)
    ]
    for constraint in single_membership_constraints:
        membership_table.constraints.remove(constraint)
    try:
        Base.metadata.create_all(engine)
    finally:
        for constraint in single_membership_constraints:
            membership_table.constraints.add(constraint)
    session = sessionmaker(bind=engine)()
    app.dependency_overrides[get_db_session] = lambda: session
    try:
        client = TestClient(app)
        _register(client, "Audit Alpha", "owner@alpha.test")
        _register(client, "Audit Beta", "owner@beta.test")
        owner_a = _headers(client, "owner@alpha.test", PWD_OWNERPASSWORD_2026)
        alpha = session.query(Organization).filter(Organization.name == "Audit Alpha").one()
        beta = session.query(Organization).filter(Organization.name == "Audit Beta").one()
        owner = session.query(User).filter(User.username == "owner@alpha.test").one()
        session.add(OrganizationMembership(
            id=uuid4(),
            organization_id=beta.id,
            user_id=owner.id,
            role="owner",
            created_at=datetime.now(UTC),
        ))
        session.commit()

        response = client.get("/api/v1/evaluations/history", headers=owner_a)
        assert response.status_code == 409
        assert "Multiple organization memberships" in response.json()["detail"]
        assert alpha.id != beta.id
    finally:
        app.dependency_overrides.clear()
        session.close()
        engine.dispose()


def test_missing_stored_hash_is_treated_as_integrity_failure():
    evidence = GH001Evidence(required_review_approvals=2, dismiss_stale_reviews=True)
    record = SimpleNamespace(evidence=None)
    persisted = SimpleNamespace(reconstructed_evidence=evidence)

    assert _stored_evidence_hash(record, persisted) == ""