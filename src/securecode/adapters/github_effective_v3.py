"""Experimental read-only GitHub rules pagination; not wired to runtime evaluation."""

from typing import Protocol
from urllib.parse import quote
from securecode.domain.gh002_effective import EffectiveBranchEvidence, normalize_observed_review_policies

NON_PR_RULE_TYPES = frozenset({"creation", "update", "deletion", "non_fast_forward", "required_linear_history", "required_signatures", "required_status_checks", "required_deployments", "merge_queue", "code_scanning", "workflows"})


class GitHubArrayReader(Protocol):
    def get_json_list(self, path: str, headers: dict[str, str]) -> tuple[int, list | None]: ...
    def get_json(self, path: str, headers: dict[str, str]) -> tuple[int, dict | None]: ...


def _read_object(client: GitHubArrayReader, path: str, headers: dict[str, str]) -> tuple[int, dict | None]:
    """Treat malformed upstream objects as unobservable, not evidence of compliance."""
    try:
        return client.get_json(path, headers)
    except UnicodeDecodeError:
        return 0, None
    except ValueError as error:
        if str(error) == "Malformed JSON response from GitHub API":
            return 0, None
        raise
    except TypeError as error:
        if str(error) in ("Expected JSON object from GitHub API", "GitHub API response did not include an HTTP status."):
            return 0, None
        raise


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


def collect_effective_policy(client: GitHubArrayReader, owner: str, repo: str,
                             headers: dict[str, str]) -> tuple[str, EffectiveBranchEvidence]:
    """Experimental conservative acquisition; 404 never proves absence of protection.

    Ruleset details are consulted for bypass actors. Unsupported or inaccessible
    sources, malformed responses and incomplete pagination remain UNKNOWN.
    """
    base = f"/repos/{quote(owner, safe='')}/{quote(repo, safe='')}"
    unknown = EffectiveBranchEvidence(None, False, None, None, None)
    repo_status, repo_data = _read_object(client, base, headers)
    if repo_status != 200 or not isinstance(repo_data, dict):
        return "", unknown
    branch = repo_data.get("default_branch")
    if not isinstance(branch, str) or not branch.strip():
        return "", unknown
    branch_path = f"{base}/branches/{quote(branch, safe='')}"
    branch_status, branch_data = _read_object(client, branch_path, headers)
    if branch_status != 200 or not isinstance(branch_data, dict) or branch_data.get("name") != branch:
        return branch, unknown

    classic_status, classic = _read_object(client, f"{branch_path}/protection", headers)
    classic_complete = classic_status == 200 and isinstance(classic, dict)
    admin_read_confirmed = False
    # Positive control for the same documented Administration:read permission.
    # A 404 alone, a token string, or account-level admin metadata is not proof.
    if classic_status == 404 and headers.get("Authorization"):
        probe_status, probe = _read_object(client, f"{base}/actions/permissions", headers)
        admin_read_confirmed = probe_status == 200 and isinstance(probe, dict) and type(probe.get("enabled")) is bool
    classic_count = None
    bypass: bool | None = False
    if classic_status == 200 and isinstance(classic, dict):
        if "required_pull_request_reviews" not in classic:
            classic_complete = False
        reviews = classic.get("required_pull_request_reviews")
        if reviews is not None:
            if not isinstance(reviews, dict):
                classic_complete = False
            else:
                count = reviews.get("required_approving_review_count")
                if type(count) is not int or count < 0:
                    classic_complete = False
                else:
                    classic_count = count
                admins = classic.get("enforce_admins")
                if not isinstance(admins, dict) or type(admins.get("enabled")) is not bool:
                    bypass = None
                elif admins["enabled"] is False:
                    bypass = True
                allowances = reviews.get("bypass_pull_request_allowances")
                if allowances is not None:
                    if not isinstance(allowances, dict) or any(not isinstance(v, list) for v in allowances.values()):
                        bypass = None
                    elif any(allowances.values()):
                        bypass = True

    rules, rules_complete = read_active_branch_rules(client, owner, repo, branch, headers)
    if isinstance(branch_data, dict) and branch_data.get("protected") is False and (classic_status == 200 or rules):
        # Signals disagree, e.g. a policy changed during collection.
        rules_complete = False
    counts: list[int] = []
    checked_rulesets: set[tuple[str, int]] = set()
    for rule in rules:
        rule_type = rule.get("type")
        if rule_type != "pull_request":
            if not isinstance(rule_type, str) or rule_type not in NON_PR_RULE_TYPES:
                rules_complete = False
            continue
        params = rule.get("parameters")
        count = params.get("required_approving_review_count") if isinstance(params, dict) else None
        if type(count) is not int or count < 0:
            rules_complete = False
            continue
        counts.append(count)
        rule_id, source_type, source = rule.get("ruleset_id"), rule.get("ruleset_source_type"), rule.get("ruleset_source")
        if type(rule_id) is not int or not isinstance(source, str) or source_type not in ("Repository", "Organization"):
            bypass = None
            continue
        key = (source, rule_id)
        if key in checked_rulesets:
            continue
        checked_rulesets.add(key)
        if source_type == "Repository" and source.lower() == f"{owner}/{repo}".lower():
            details_path = f"{base}/rulesets/{rule_id}"
        elif source_type == "Organization" and source.lower() == owner.lower():
            details_path = f"/orgs/{quote(source, safe='')}/rulesets/{rule_id}"
        else:
            bypass = None
            continue
        status, details = _read_object(client, details_path, headers)
        if (status != 200 or not isinstance(details, dict) or details.get("enforcement") != "active"
                or type(details.get("id")) is not int or details.get("id") != rule_id
                or details.get("source_type") != source_type or not isinstance(details.get("source"), str)
                or details["source"].lower() != source.lower() or details.get("target") != "branch"):
            bypass = None
            continue
        actors = details.get("bypass_actors")
        if not isinstance(actors, list):
            bypass = None
        elif actors:
            bypass = True

    # A positive Administration:read control makes a classic 404 interpretable
    # only if branch metadata and the complete active-rules result agree.
    if classic_status == 404 and admin_read_confirmed and rules_complete and isinstance(branch_data, dict):
        protected = branch_data.get("protected")
        if (protected is False and not rules) or (protected is True and bool(rules)):
            classic_complete = True


    evidence = normalize_observed_review_policies(
        branch_exists=True, classic_complete=classic_complete, rulesets_complete=rules_complete,
        classic_review_count=classic_count, ruleset_review_counts=tuple(counts), unbounded_bypass=bypass)
    return branch, evidence
