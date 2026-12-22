import os
import secrets
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from securecode.adapters.postgres.models import User
from securecode.api.app import app
from securecode.api.dependencies import get_db_session
from securecode.engine.evaluator import EvaluationStatus
from securecode.models.gh002 import GH002Evidence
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

def mock_persisted_gh002(status: EvaluationStatus, evidence: GH002Evidence):
    return PersistedEvaluation(
        id=uuid4(),
        control_id="GH-002",
        rule_id="GH-002-RULE",
        rule_version=1,
        status=status,
        collected_at=datetime.now(timezone.utc),
        evaluated_at=datetime.now(timezone.utc),
        evidence_id=uuid4(),
        source_type="GitHub",
        source_repository="owner/repo",
        source_branch=evidence.default_branch,
        reconstructed_evidence=evidence
    )

@patch("securecode.api.app.evaluate_and_store_gh002")
def test_gh002_pass(mock_eval):
    evidence = GH002Evidence(default_branch="main", protection_enabled=True)
    mock_eval.return_value = mock_persisted_gh002(EvaluationStatus.PASS, evidence)
    
    response = client.post("/api/v1/evaluations/gh-002", headers=auth_headers, json={
        "owner": "owner",
        "repository": "repo"
    })
    
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "PASS"
    assert data["evidence"]["protection_enabled"] is True

@patch("securecode.api.app.evaluate_and_store_gh002")
def test_gh002_unknown(mock_eval):
    evidence = GH002Evidence(default_branch="main", protection_enabled=None)
    mock_eval.return_value = mock_persisted_gh002(EvaluationStatus.UNKNOWN, evidence)
    
    response = client.post("/api/v1/evaluations/gh-002", headers=auth_headers, json={
        "owner": "owner",
        "repository": "repo"
    })
    
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "UNKNOWN"

@patch("securecode.api.app.evaluate_and_store_gh002")
def test_gh002_infrastructure_failure(mock_eval):
    mock_eval.side_effect = RuntimeError("Database connection failed")
    
    response = client.post("/api/v1/evaluations/gh-002", headers=auth_headers, json={
        "owner": "owner",
        "repository": "repo"
    })
    
    assert response.status_code == 502

def test_gh002_invalid_input():
    response = client.post("/api/v1/evaluations/gh-002", headers=auth_headers, json={
        "owner": "owner"
    })
    assert response.status_code == 422
