import json
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError, URLError

import pytest

from securecode.adapters.github import get_gh001_evidence, get_gh002_evidence, list_repository_branches
from securecode.engine.evaluator import EvaluationStatus, evaluate_gh001


@pytest.fixture
def mock_urlopen():
    with patch("urllib.request.urlopen") as mock:
        yield mock

def _create_mock_response(data, status=200):
    mock_resp = MagicMock()
    mock_resp.status = status
    mock_resp.read.return_value = json.dumps(data).encode("utf-8")
    # To support context manager `with urlopen(...) as response:`
    mock_resp.__enter__.return_value = mock_resp
    return mock_resp


def _observable_branch_responses(protection_payload):
    return [
        _create_mock_response({"default_branch": "main"}),
        _create_mock_response({"name": "main"}),
        _create_mock_response(protection_payload),
    ]

def test_github_adapter_success_pass(mock_urlopen):
    """1, 2: Successful complete response resulting in PASS (approvals=2, dismiss=true)"""
    mock_urlopen.side_effect = _observable_branch_responses({
        "required_pull_request_reviews": {
            "required_approving_review_count": 2,
            "dismiss_stale_reviews": True
        }
    })
    
    evidence = get_gh001_evidence("owner", "repo", "main")
    assert evidence.required_review_approvals == 2
    assert evidence.dismiss_stale_reviews is True
    
    # Integration style assertion
    assert evaluate_gh001(evidence) == EvaluationStatus.PASS

def test_github_adapter_success_fail_low_approvals(mock_urlopen):
    """3: Approvals below required threshold"""
    mock_urlopen.side_effect = _observable_branch_responses({
        "required_pull_request_reviews": {
            "required_approving_review_count": 1,
            "dismiss_stale_reviews": True
        }
    })
    
    evidence = get_gh001_evidence("owner", "repo", "main")
    assert evidence.required_review_approvals == 1
    assert evaluate_gh001(evidence) == EvaluationStatus.FAIL

def test_github_adapter_success_fail_no_dismiss(mock_urlopen):
    """4: dismiss_stale = false"""
    mock_urlopen.side_effect = _observable_branch_responses({
        "required_pull_request_reviews": {
            "required_approving_review_count": 2,
            "dismiss_stale_reviews": False
        }
    })
    
    evidence = get_gh001_evidence("owner", "repo", "main")
    assert evidence.dismiss_stale_reviews is False
    assert evaluate_gh001(evidence) == EvaluationStatus.FAIL

def test_github_adapter_ambiguous_protection_404_is_unknown(mock_urlopen):
    """A visible branch does not establish access to its protection endpoint."""
    mock_urlopen.side_effect = [
        _create_mock_response({"default_branch": "main"}),
        _create_mock_response({"name": "main"}),
        HTTPError("url", 404, "Not Found", {}, None),
    ]
    
    evidence = get_gh001_evidence("owner", "repo", "main")
    assert evidence.required_review_approvals is None
    assert evidence.dismiss_stale_reviews is None
    assert evaluate_gh001(evidence) == EvaluationStatus.UNKNOWN

def test_github_adapter_no_review_requirement_is_non_conformant(mock_urlopen):
    """An observable protected branch without review settings is a FAIL."""
    mock_urlopen.side_effect = _observable_branch_responses({
        "required_status_checks": {}
    })
    
    evidence = get_gh001_evidence("owner", "repo", "main")
    assert evidence.required_review_approvals == 0
    assert evidence.dismiss_stale_reviews is False
    assert evaluate_gh001(evidence) == EvaluationStatus.FAIL

def test_github_adapter_permission_failure(mock_urlopen):
    """7: authentication/permission failure (403 or 401)"""
    mock_urlopen.side_effect = HTTPError("url", 403, "Forbidden", {}, None)
    
    evidence = get_gh001_evidence("owner", "repo", "main")
    assert evidence.required_review_approvals is None
    assert evaluate_gh001(evidence) == EvaluationStatus.UNKNOWN

def test_github_adapter_repo_not_found(mock_urlopen):
    """8: repository or branch not found (404)"""
    mock_urlopen.side_effect = HTTPError("url", 404, "Not Found", {}, None)
    
    evidence = get_gh001_evidence("owner", "repo", "main")
    assert evidence.required_review_approvals is None
    assert evaluate_gh001(evidence) == EvaluationStatus.UNKNOWN

def test_github_adapter_malformed_response(mock_urlopen):
    """9: malformed unexpected response (non-JSON or non-dict)"""
    # Non-JSON
    mock_resp = MagicMock()
    mock_resp.read.return_value = b"Not JSON"
    mock_resp.__enter__.return_value = mock_resp
    mock_urlopen.return_value = mock_resp
    
    with pytest.raises(ValueError, match="Malformed JSON"):
        get_gh001_evidence("owner", "repo", "main")
        
    # JSON array instead of object
    mock_urlopen.return_value = _create_mock_response([1, 2, 3])
    with pytest.raises(TypeError, match="Expected JSON object"):
        get_gh001_evidence("owner", "repo", "main")

def test_github_adapter_network_failure(mock_urlopen):
    """10: network/HTTP failure (e.g. 500 or URLError)"""
    # HTTP 500
    mock_urlopen.side_effect = HTTPError("url", 500, "Internal Server Error", {}, None)
    with pytest.raises(RuntimeError, match="unexpected HTTP status"):
        get_gh001_evidence("owner", "repo", "main")
        
    # URLError
    mock_urlopen.side_effect = URLError("Name or service not known")
    with pytest.raises(RuntimeError, match="Network error"):
        get_gh001_evidence("owner", "repo", "main")


def test_github_urls_encode_branch_path_segments(mock_urlopen):
    mock_urlopen.side_effect = _observable_branch_responses({
        "required_pull_request_reviews": {"required_approving_review_count": 2, "dismiss_stale_reviews": True}
    })

    get_gh001_evidence("owner", "repo", "release/2026")

    assert "/branches/release%2F2026" in mock_urlopen.call_args_list[1].args[0].full_url


def test_gh002_upstream_server_errors_are_not_misclassified_as_unknown(mock_urlopen):
    mock_urlopen.side_effect = HTTPError("url", 503, "Unavailable", {}, None)

    with pytest.raises(RuntimeError, match="unexpected HTTP status: 503"):
        get_gh002_evidence("owner", "repo")


def test_github_requests_use_a_bounded_timeout(mock_urlopen):
    mock_urlopen.side_effect = _observable_branch_responses({
        "required_pull_request_reviews": {"required_approving_review_count": 2, "dismiss_stale_reviews": True}
    })

    get_gh001_evidence("owner", "repo", "main")

    assert all(call.kwargs["timeout"] == 10.0 for call in mock_urlopen.call_args_list)


def test_branch_discovery_paginates_deduplicates_and_keeps_default_first():
    class Client:
        def __init__(self):
            self.paths = []

        def get_json_list(self, path, headers):
            return self.get_json(path, headers)

        def get_json(self, path, headers):
            self.paths.append(path)
            if path == "/repos/owner/repo":
                return 200, {"default_branch": "main"}
            if "&page=1" in path:
                return 200, [{"name": "feature/z"}, {"name": "main"}]  # short page ends pagination
            raise AssertionError(path)

    client = Client()
    default_branch, branches = list_repository_branches("owner", "repo", client=client)
    assert default_branch == "main"
    assert branches == ["main", "feature/z"]
    assert any("per_page=100&page=1" in path for path in client.paths)


def test_branch_discovery_maps_github_permission_failure():
    class Client:
        def get_json(self, path, headers):
            return 403, None

    with pytest.raises(PermissionError):
        list_repository_branches("owner", "repo", client=Client())


def test_branch_discovery_reads_multiple_pages():
    class Client:
        def get_json_list(self, path, headers):
            return self.get_json(path, headers)

        def get_json(self, path, headers):
            if path == "/repos/owner/repo":
                return 200, {"default_branch": "main"}
            if "&page=1" in path:
                return 200, [{"name": f"branch-{i:03d}"} for i in range(100)]
            assert "&page=2" in path
            return 200, [{"name": "feature/extra"}, {"name": "branch-000"}]

    default, branches = list_repository_branches("owner", "repo", client=Client())
    assert default == "main"
    assert len(branches) == 102
    assert "feature/extra" in branches
