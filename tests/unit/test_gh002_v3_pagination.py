import pytest
from securecode.adapters.github_effective_v3 import read_active_branch_rules


class FakeReader:
    def __init__(self, pages):
        self.pages = pages
        self.paths = []

    def get_json_list(self, path, headers):
        self.paths.append(path)
        return self.pages[len(self.paths) - 1]


def test_multiple_pages_are_all_collected_and_branch_is_encoded():
    client = FakeReader([(200, [{"type": "deletion"}] * 100), (200, [{"type": "pull_request"}])])
    rules, complete = read_active_branch_rules(client, "owner", "repo", "release/test", {})
    assert complete and len(rules) == 101
    assert "release%2Ftest?per_page=100&page=1" in client.paths[0]
    assert client.paths[1].endswith("page=2")


@pytest.mark.parametrize("last", [(403, None), (404, None), (200, ["invalid"]), (200, None)])
def test_ambiguous_or_invalid_later_page_discards_partial_rules(last):
    client = FakeReader([(200, [{"type": "deletion"}] * 100), last])
    assert read_active_branch_rules(client, "o", "r", "main", {}) == ([], False)


def test_page_limit_is_incomplete():
    client = FakeReader([(200, [{"type": "deletion"}] * 100)])
    assert read_active_branch_rules(client, "o", "r", "main", {}, max_pages=1) == ([], False)


def test_exact_page_boundary_requires_empty_next_page():
    client = FakeReader([(200, [{"type": "deletion"}] * 100), (200, [])])
    rules, complete = read_active_branch_rules(client, "o", "r", "main", {})
    assert complete and len(rules) == 100 and len(client.paths) == 2


def test_zero_page_limit_is_rejected():
    with pytest.raises(ValueError):
        read_active_branch_rules(FakeReader([]), "o", "r", "main", {}, max_pages=0)


def test_list_client_rejects_remote_paths_and_raises_for_server_errors(monkeypatch):
    from urllib.error import HTTPError
    from securecode.adapters.github import UrllibGitHubHttpClient
    client = UrllibGitHubHttpClient()
    with pytest.raises(ValueError):
        client.get_json_list("//evil.example/path", {})
    def fail(request, timeout):
        raise HTTPError(request.full_url, 500, "server error", {}, None)
    monkeypatch.setattr("urllib.request.urlopen", fail)
    with pytest.raises(RuntimeError, match="500"):
        client.get_json_list("/repos/o/r/rules/branches/main", {})


@pytest.mark.parametrize("payload", [b"{}", b"not-json", b"\xff"])
def test_list_client_invalid_payload_is_incomplete(monkeypatch, payload):
    from unittest.mock import MagicMock
    from securecode.adapters.github import UrllibGitHubHttpClient
    response = MagicMock()
    response.status = 200
    response.read.return_value = payload
    response.__enter__.return_value = response
    monkeypatch.setattr("urllib.request.urlopen", lambda request, timeout: response)
    assert UrllibGitHubHttpClient().get_json_list("/repos/o/r/rules/branches/main", {}) == (200, None)
