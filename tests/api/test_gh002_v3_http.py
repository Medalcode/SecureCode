"""In-process HTTP integration with simulated GitHub and in-memory persistence."""
import importlib
from types import SimpleNamespace
from uuid import uuid4
import pytest
from fastapi.testclient import TestClient
from securecode.api.dependencies import get_current_user, get_db_session, get_github_token
from securecode.ports.evaluation_repository import PersistedEvaluation


@pytest.fixture
def setup_v3(monkeypatch):
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DATABASE_URL", "sqlite:///:memory:")
    monkeypatch.setenv("JWT_SECRET_KEY", "test-secret-key-that-is-at-least-32-bytes-long")
    api = importlib.import_module("securecode.api.app")
    github = importlib.import_module("securecode.adapters.github")
    state = {"count": 1, "classic_status": 200, "rules": [], "protected": True, "bypass": [], "probe_status": 403, "released": []}

    class Upstream:
        def get_json(self, path, headers):
            if state.get("transport_error"):
                raise RuntimeError("simulated upstream failure")
            if state.get("unexpected_error"):
                raise TypeError("simulated unexpected failure")
            if state.get("malformed"):
                raise ValueError("Malformed JSON response from GitHub API")
            if path.endswith("/actions/permissions"):
                return state["probe_status"], {"enabled": True}
            if path.endswith("/protection"):
                return state["classic_status"], {"required_pull_request_reviews": {"required_approving_review_count": state["count"]}, "enforce_admins": {"enabled": True}}
            if "/rulesets/" in path:
                return 200, {"id": 7, "source": "example/repo", "source_type": "Repository", "target": "branch", "enforcement": "active", "bypass_actors": state["bypass"]}
            if "/branches/" in path:
                return 200, {"name": "main", "protected": state["protected"]}
            return 200, {"default_branch": "main"}
        def get_json_list(self, path, headers):
            return 200, state["rules"]

    class MemoryRepo:
        def save_gh002_evaluation(self, **v):
            self.value = PersistedEvaluation(id=v["evaluation_id"], evidence_id=v["evidence_id"], control_id="GH-002",
                rule_id=v["rule_id"], rule_version=v["rule_version"], rule_snapshot=v["rule_snapshot"], status=v["status"],
                collected_at=v["collected_at"], evaluated_at=v["evaluated_at"], source_type="GitHub",
                source_repository=v["source_repository"], source_branch=v["source_branch"],
                reconstructed_evidence=v["evidence"], requested_by_user_id=v["requested_by_user_id"])
        def get_evaluation(self, evaluation_id):
            return self.value

    monkeypatch.setattr(github, "github_http_client_from_environment", lambda: Upstream())
    monkeypatch.setattr(api, "PostgresEvaluationRepository_Dependency_Wrapper", lambda session: MemoryRepo())
    monkeypatch.setattr(api, "_require_repository_authorization", lambda *args: None)
    monkeypatch.setattr(api, "_reserve_trial_evaluation", lambda *args: "reservation")
    monkeypatch.setattr(api, "_complete_trial_evaluation", lambda *args: None)
    monkeypatch.setattr(api, "_release_trial_evaluation", lambda session, reservation: state["released"].append(reservation))
    api.app.dependency_overrides[get_db_session] = lambda: object()
    api.app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=uuid4())
    api.app.dependency_overrides[get_github_token] = lambda: "test-only-token"
    try:
        with TestClient(api.app) as client:
            yield client, state
    finally:
        api.app.dependency_overrides.clear()


@pytest.mark.parametrize("count,upstream_status,expected", [(1, 200, "PASS"), (0, 200, "FAIL"), (1, 404, "UNKNOWN")])
def test_v3_http_integration(setup_v3, count, upstream_status, expected):
    client, state = setup_v3
    state.update(count=count, classic_status=upstream_status)
    response = client.post("/api/v2/evaluations/gh-002", json={"owner": "example", "repository": "repo"})
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["status"] == expected
    assert data["rule"]["version"] == 3
    assert data["evidence"]["contract_version"] == "3.0"
    assert len(data["evidence"]["hash"]) == 64


def test_v3_ruleset_only_and_bypass(setup_v3):
    client, state = setup_v3
    state["classic_status"] = 404
    state["probe_status"] = 200
    state["rules"] = [{"type": "pull_request", "parameters": {"required_approving_review_count": 1},
                       "ruleset_id": 7, "ruleset_source_type": "Repository", "ruleset_source": "example/repo"}]
    request = {"owner": "example", "repository": "repo"}
    response = client.post("/api/v2/evaluations/gh-002", json=request)
    assert response.status_code == 200 and response.json()["status"] == "PASS"
    state["bypass"] = [{"actor_id": 1}]
    response = client.post("/api/v2/evaluations/gh-002", json=request)
    assert response.status_code == 200 and response.json()["status"] == "UNKNOWN"


def test_v3_http_confirmed_absence_and_limited_permissions(setup_v3):
    client, state = setup_v3
    state.update(classic_status=404, protected=False, probe_status=200)
    request = {"owner": "example", "repository": "repo"}
    response = client.post("/api/v2/evaluations/gh-002", json=request)
    assert response.status_code == 200 and response.json()["status"] == "FAIL"
    state["probe_status"] = 403
    response = client.post("/api/v2/evaluations/gh-002", json=request)
    assert response.status_code == 200 and response.json()["status"] == "UNKNOWN"


def test_v3_transport_failure_is_http_502(setup_v3):
    client, state = setup_v3
    state["transport_error"] = True
    response = client.post("/api/v2/evaluations/gh-002", json={"owner": "example", "repository": "repo"})
    assert response.status_code == 502
    assert state["released"] == ["reservation"]


def test_v3_unexpected_error_releases_reservation(setup_v3):
    client, state = setup_v3
    state["unexpected_error"] = True
    response = client.post("/api/v2/evaluations/gh-002", json={"owner": "example", "repository": "repo"})
    assert response.status_code == 500
    assert state["released"] == ["reservation"]


def test_v3_malformed_upstream_evidence_is_unknown(setup_v3):
    client, state = setup_v3
    state["malformed"] = True
    response = client.post("/api/v2/evaluations/gh-002", json={"owner": "example", "repository": "repo"})
    assert response.status_code == 200
    assert response.json()["status"] == "UNKNOWN"
