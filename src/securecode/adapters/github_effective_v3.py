"""Experimental read-only GitHub rules pagination; not wired to runtime evaluation."""

from typing import Protocol
from urllib.parse import quote


class GitHubArrayReader(Protocol):
    def get_json_list(self, path: str, headers: dict[str, str]) -> tuple[int, list | None]: ...


def read_active_branch_rules(client: GitHubArrayReader, owner: str, repo: str, branch: str,
                             headers: dict[str, str], *, max_pages: int = 20) -> tuple[list[dict], bool]:
    """Read all pages or mark evidence incomplete; exceptions signal technical errors.

    Ignore accumulated rules on access or shape failure. A limit breach is incomplete,
    never an empty authoritative result. Details and bypass still require separate reads.
    """
    if max_pages < 1:
        raise ValueError("max_pages must be positive")
    path = f"/repos/{quote(owner, safe='')}/{quote(repo, safe='')}/rules/branches/{quote(branch, safe='')}"
    rules: list[dict] = []
    for page in range(1, max_pages + 1):
        status, data = client.get_json_list(f"{path}?per_page=100&page={page}", headers)
        if status != 200 or not isinstance(data, list) or len(data) > 100:
            return [], False
        if any(not isinstance(item, dict) for item in data):
            return [], False
        rules.extend(data)
        if len(data) < 100:
            return rules, True
    return [], False
