import os
import secrets
import pytest
from unittest.mock import MagicMock
from fastapi.testclient import TestClient
from uuid import uuid4

from securecode.api.app import app
from securecode.api.dependencies import get_db_session
from securecode.adapters.postgres.models import User
from securecode.api.security import hash_password
from tests.conftest import issue_access_token

os.environ.setdefault("JWT_SECRET_KEY", secrets.token_urlsafe(48))
os.environ["JWT_ALGORITHM"] = "HS256"

mock_sessions = []

class DummyUser:
    def __init__(self, id, username, password_hash, active, role="analyst"):
        self.id = id
        self.username = username
        self.password_hash = password_hash
        self.active = active
        self.role = role

mock_user_id = uuid4()
mock_user = DummyUser(
    id=mock_user_id,
    username="testuser",
    password_hash=hash_password("correctpassword"),
    active=True
)

inactive_user_id = uuid4()
inactive_user = DummyUser(
    id=inactive_user_id,
    username="inactiveuser",
    password_hash=hash_password("correctpassword"),
    active=False
)

def mock_session():
    class MockQuery:
        def __init__(self, model):
            self.model = model
            self.filters = []
            
        def filter(self, *args):
            self.filters.extend(args)
            return self
            
        def first(self):
            if not self.filters:
                return None

            expr = self.filters[0]
            val = getattr(getattr(expr, "right", None), "value", None)

            if self.model.__name__ == "UserSession":
                return next((item for item in mock_sessions if item.jti == str(val) and item.revoked_at is None), None)

            if str(val) == "testuser":
                return mock_user
            if str(val) == "inactiveuser":
                return inactive_user
            if str(val) == str(mock_user_id):
                return mock_user
            if str(val) == str(inactive_user_id):
                return inactive_user
            return None

    class _MockSession:
        def query(self, model):
            return MockQuery(model)

        def add(self, item):
            if item.__class__.__name__ == "UserSession":
                mock_sessions.append(item)

        def delete(self, _):
            pass

        def commit(self):
            pass

    return _MockSession()

import pytest

@pytest.fixture(autouse=True)
def setup_auth_mock_session():
    app.dependency_overrides[get_db_session] = mock_session
    yield
    app.dependency_overrides.clear()

client = TestClient(app)

def test_login_success():
    response = client.post("/api/v1/auth/token", data={
        "username": "testuser",
        "password": "correctpassword"
    })
    assert response.status_code == 200
    assert "access_token" in response.json()
    assert response.json()["token_type"] == "bearer"


def test_login_normalizes_username_case_and_surrounding_whitespace():
    response = client.post("/api/v1/auth/token", data={
        "username": "  TESTUSER  ",
        "password": "correctpassword"
    })
    assert response.status_code == 200

def test_current_user_profile_exposes_no_password_material():
    token = issue_access_token(mock_session(), mock_user_id)
    response = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200
    assert response.json() == {"username": "testuser", "active": True, "role": "analyst"}

def test_login_invalid_password():
    response = client.post("/api/v1/auth/token", data={
        "username": "testuser",
        "password": "wrongpassword"
    })
    assert response.status_code == 401
    assert "Incorrect username or password" in response.json()["detail"]

def test_login_invalid_username():
    response = client.post("/api/v1/auth/token", data={
        "username": "unknownuser",
        "password": "correctpassword"
    })
    assert response.status_code == 401

def test_login_inactive_user():
    response = client.post("/api/v1/auth/token", data={
        "username": "inactiveuser",
        "password": "correctpassword"
    })
    assert response.status_code == 401
    assert response.json()["detail"] == "Incorrect username or password"
    assert response.headers["www-authenticate"] == "Bearer"

def test_protected_endpoints_reject_unauthenticated():
    response = client.post("/api/v1/evaluations/gh-001", json={
        "owner": "Medalcode",
        "repository": "repo",
        "branch": "main"
    })
    assert response.status_code == 401
    
    response = client.post("/api/v1/evaluations/gh-002", json={
        "owner": "Medalcode",
        "repository": "repo"
    })
    assert response.status_code == 401


@pytest.mark.parametrize("route,payload", [
    ("/api/v1/evaluations/gh-001", {"owner": "Medalcode", "repository": "repo", "branch": "main"}),
    ("/api/v1/evaluations/gh-002", {"owner": "Medalcode", "repository": "repo"}),
])
@pytest.mark.parametrize("token_kind", ["invalid", "inactive", "unknown"])
def test_protected_endpoints_reject_invalid_or_unauthorized_token(route, payload, token_kind):
    if token_kind == "invalid":
        token = "invalid.jwt.token"
    elif token_kind == "inactive":
        token = issue_access_token(mock_session(), inactive_user_id)
    else:
        token = issue_access_token(mock_session(), uuid4())

    response = client.post(route, headers={"Authorization": f"Bearer {token}"}, json=payload)
    assert response.status_code == 401
