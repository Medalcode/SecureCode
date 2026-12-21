import os
import secrets
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from securecode.adapters.postgres.models import User
from securecode.api.app import app
from securecode.api.dependencies import get_current_user, get_db_session
from securecode.engine.evaluator import EvaluationStatus
from securecode.models.gh001 import GH001Evidence
from securecode.models.gh003 import GH003Evidence
from securecode.ports.evaluation_repository import PersistedEvaluation
from tests.conftest import issue_access_token

os.environ.setdefault("JWT_SECRET_KEY", secrets.token_urlsafe(48))
os.environ["JWT_ALGORITHM"] = "HS256"

from securecode.api.security import hash_password


class DummyUser:
    def __init__(self, id, username, password_hash, active):
        self.id = id
        self.username = username
        self.password_hash = password_hash
        self.active = active

mock_user_id = uuid4()
mock_user = DummyUser(
    id=mock_user_id,
    username="testuser",
    password_hash=hash_password("correctpassword"),
    active=True
)

mock_sessions = []

def mock_session():
    class MockQuery:
        def __init__(self, model):
            self.model = model
            self.filters = []
            
        def filter(self, *args):
            self.filters.extend(args)
            return self

        def join(self, *args):
            return self

        def order_by(self, *args):
            return self
            
        def first(self):
            if self.model.__name__ == "EnterpriseTrial":
                return None
            if not self.filters:
                return None
            expr = self.filters[0]
            val = getattr(getattr(expr, "right", None), "value", None)
            if self.model.__name__ == "UserSession":
                return next((item for item in mock_sessions if item.jti == str(val) and item.revoked_at is None), None)
            if str(val) == "testuser":
                return mock_user
            if str(val) == str(mock_user_id):
                return mock_user
            return None

    class _MockSession:
        def query(self, model):
            return MockQuery(model)

        def add(self, item):
            if item.__class__.__name__ == "UserSession":
                mock_sessions.append(item)

    return _MockSession()

@pytest.fixture(autouse=True)
def setup_mock_session():
    app.dependency_overrides[get_db_session] = mock_session
    yield
    app.dependency_overrides.clear()

client = TestClient(app)
auth_headers = {}

@pytest.fixture(autouse=True)
def _auth_headers():
    global auth_headers
    token = issue_access_token(mock_session(), mock_user_id)
    auth_headers = {"Authorization": f"Bearer {token}"}

def mock_persisted_evaluation(status: EvaluationStatus, evidence: GH001Evidence):
    return PersistedEvaluation(
        id=uuid4(),
        control_id="GH-001",
        rule_id="GH-001-RULE",
        rule_version=1,
        status=status,
        collected_at=datetime.now(timezone.utc),
        evaluated_at=datetime.now(timezone.utc),
        evidence_id=uuid4(),
        source_type="GitHub",
        source_repository="owner/repo",
        source_branch="main",
        reconstructed_evidence=evidence
    )

def test_health():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}

@patch("securecode.api.app.evaluate_and_store_gh001")
def test_gh001_pass(mock_eval):
    evidence = GH001Evidence(required_review_approvals=2, dismiss_stale_reviews=True)
    mock_eval.return_value = mock_persisted_evaluation(EvaluationStatus.PASS, evidence)
    
    response = client.post("/api/v1/evaluations/gh-001", headers=auth_headers, json={
        "owner": "Medalcode",
        "repository": "repo",
        "branch": "main"
    })
    
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "PASS"
    assert data["evidence"]["required_review_approvals"] == 2

@patch("securecode.api.app.evaluate_and_store_gh001")
def test_gh001_unknown(mock_eval):
    evidence = GH001Evidence(required_review_approvals=None, dismiss_stale_reviews=None)
    mock_eval.return_value = mock_persisted_evaluation(EvaluationStatus.UNKNOWN, evidence)
    
    response = client.post("/api/v1/evaluations/gh-001", headers=auth_headers, json={
        "owner": "Medalcode",
        "repository": "repo",
        "branch": "main"
    })
    
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "UNKNOWN"


@patch("securecode.api.app.evaluate_and_store_gh003")
def test_gh003_signed_commit_policy(mock_eval):
    evidence = GH003Evidence(branch="main", required_signatures_enabled=True)
    persisted = mock_persisted_evaluation(EvaluationStatus.PASS, evidence)
    persisted.control_id = "GH-003"
    persisted.rule_id = "GH-003-RULE"
    mock_eval.return_value = persisted

    response = client.post("/api/v1/evaluations/gh-003", headers=auth_headers, json={
        "owner": "Medalcode", "repository": "repo", "branch": "main"
    })

    assert response.status_code == 200
    assert response.json()["control_id"] == "GH-003"
    assert response.json()["evidence"]["required_signatures_enabled"] is True


@patch("securecode.api.app.PostgresEvaluationRepository_Dependency_Wrapper")
def test_evaluation_detail_returns_immutable_evidence(mock_repository_factory):
    """A history selection must retrieve the originally persisted evidence."""
    evidence = GH001Evidence(required_review_approvals=2, dismiss_stale_reviews=True)
    persisted = mock_persisted_evaluation(EvaluationStatus.PASS, evidence)
    stored_record = MagicMock(requested_by_user_id=mock_user_id)
    session = MagicMock()
    session.query.return_value.filter.return_value.first.return_value = stored_record
    repository = mock_repository_factory.return_value
    repository.get_evaluation.return_value = persisted

    app.dependency_overrides[get_db_session] = lambda: session
    app.dependency_overrides[get_current_user] = lambda: MagicMock(id=mock_user_id, role="admin")
    try:
        response = client.get(f"/api/v1/evaluations/{persisted.id}")
    finally:
        app.dependency_overrides.pop(get_current_user, None)

    assert response.status_code == 200
    data = response.json()
    assert data["evaluation_id"] == str(persisted.id)
    assert data["evidence"]["required_review_approvals"] == 2
    assert data["evidence"]["dismiss_stale_reviews"] is True
    assert len(data["evidence"]["hash"]) == 64


@patch("securecode.api.app.PostgresEvaluationRepository_Dependency_Wrapper")
def test_evaluation_detail_supports_gh003_evidence(mock_repository_factory):
    evidence = GH003Evidence(branch="main", required_signatures_enabled=True)
    persisted = mock_persisted_evaluation(EvaluationStatus.PASS, evidence)
    persisted.control_id = "GH-003"
    persisted.rule_id = "GH-003-RULE"
    stored_record = MagicMock(requested_by_user_id=mock_user_id)
    session = MagicMock()
    session.query.return_value.filter.return_value.first.return_value = stored_record
    mock_repository_factory.return_value.get_evaluation.return_value = persisted

    app.dependency_overrides[get_db_session] = lambda: session
    app.dependency_overrides[get_current_user] = lambda: MagicMock(id=mock_user_id, role="admin")
    try:
        response = client.get(f"/api/v1/evaluations/{persisted.id}")
    finally:
        app.dependency_overrides.pop(get_current_user, None)

    assert response.status_code == 200
    assert response.json()["evidence"]["required_signatures_enabled"] is True
    assert response.json()["evidence"]["branch"] == "main"

@patch("securecode.api.app.evaluate_and_store_gh001")
def test_gh001_infrastructure_failure(mock_eval):
    mock_eval.side_effect = RuntimeError("Database connection failed")
    
    response = client.post("/api/v1/evaluations/gh-001", headers=auth_headers, json={
        "owner": "Medalcode",
        "repository": "repo",
        "branch": "main"
    })
    
    assert response.status_code == 502
    assert response.json()["detail"] == "Infrastructure or upstream communication failure"

def test_gh001_invalid_input():
    # Missing branch
    response = client.post("/api/v1/evaluations/gh-001", headers=auth_headers, json={
        "owner": "Medalcode",
        "repository": "repo"
    })
    assert response.status_code == 422
