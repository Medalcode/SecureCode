"""Simulated GitHub SSO denials through the real HTTP adapter; no network calls."""
import io
import json
from urllib.error import HTTPError
from urllib.parse import urlsplit

import pytest

from securecode.adapters.github import UrllibGitHubHttpClient
from securecode.adapters.github_effective_v3 import collect_effective_policy
from securecode.domain.gh002_effective import evaluate_effective_branch
from securecode.engine.types import EvaluationStatus


class Response:
    status = 200

    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return json.dumps(self.payload).encode("utf-8")


@pytest.mark.parametrize("denied_stage", ["repository", "branch", "classic", "rules", "organization"])
def test_sso_403_stays_unknown_through_http_adapter(monkeypatch, denied_stage):
    rule = {"type": "pull_request", "parameters": {"required_approving_review_count": 1},
            "ruleset_id": 9, "ruleset_source_type": "Organization", "ruleset_source": "owner"}
    responses = {
        "/repos/owner/repo": ("repository", {"default_branch": "main"}),
        "/repos/owner/repo/branches/main": ("branch", {"name": "main", "protected": True}),
        "/repos/owner/repo/branches/main/protection": ("classic", {"required_pull_request_reviews": None}),
        "/repos/owner/repo/rules/branches/main": ("rules", [rule]),
        "/orgs/owner/rulesets/9": ("organization", {"id": 9, "source_type": "Organization", "source": "owner", "target": "branch", "enforcement": "active", "bypass_actors": []}),
    }

    def open_url(request, timeout):
        path = urlsplit(request.full_url).path
        stage, payload = responses[path]
        if stage == denied_stage:
            raise HTTPError(request.full_url, 403, "Forbidden", {"X-GitHub-SSO": "required; url=https://github.com/orgs/owner/sso"}, io.BytesIO(b"{}"))
        return Response(payload)

    monkeypatch.setattr("urllib.request.urlopen", open_url)
    branch, evidence = collect_effective_policy(UrllibGitHubHttpClient(), "owner", "repo", {"Authorization": "Bearer dummy"})
    assert evaluate_effective_branch(evidence) == EvaluationStatus.UNKNOWN
    assert branch == ("" if denied_stage == "repository" else "main")
