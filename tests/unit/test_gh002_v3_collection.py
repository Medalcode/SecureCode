"""Contract tests for experimental v3 acquisition; all upstream responses simulated."""
import pytest
from securecode.adapters.github_effective_v3 import collect_effective_policy
from securecode.domain.gh002_effective import evaluate_effective_branch
from securecode.engine.types import EvaluationStatus


class Client:
    def __init__(self, classic, rules=None, details=None, repo_status=200, branch_status=200, rules_status=200, branch_data=None, permissions=None, probe=(403, None)):
        self.classic, self.rules, self.details = classic, rules or [], details
        self.repo_status, self.branch_status, self.rules_status = repo_status, branch_status, rules_status
        self.branch_data = {"name": "main", **(branch_data or {})}
        self.permissions = permissions
        self.probe = probe
        self.paths = []

    def get_json(self, path, headers):
        self.paths.append(path)
        if path.endswith("/actions/permissions"):
            return self.probe
        if path.endswith("/protection"):
            return self.classic
        if "/rulesets/" in path:
            return self.details if self.details is not None else (404, None)
        if "/branches/" in path:
            return self.branch_status, self.branch_data
        return self.repo_status, {"default_branch": "main", "permissions": self.permissions}

    def get_json_list(self, path, headers):
        return self.rules_status, self.rules if self.rules_status == 200 else None


def classic(count=1, admins=True):
    return (200, {"required_pull_request_reviews": {"required_approving_review_count": count}, "enforce_admins": {"enabled": admins}})


def outcome(client):
    branch, evidence = collect_effective_policy(client, "owner", "repo", {})
    return branch, evaluate_effective_branch(evidence)


def details(actors=None, **changes):
    value = {"id": 9, "source": "owner/repo", "source_type": "Repository", "target": "branch", "enforcement": "active", "bypass_actors": actors or []}
    value.update(changes)
    return 200, value


@pytest.mark.parametrize("client,expected", [
    (Client(classic()), EvaluationStatus.PASS),
    (Client(classic(0)), EvaluationStatus.FAIL),
    (Client((200, {"required_pull_request_reviews": None})), EvaluationStatus.FAIL),
    (Client(classic(admins=False)), EvaluationStatus.UNKNOWN),
    (Client((404, None)), EvaluationStatus.UNKNOWN),
    (Client((200, {})), EvaluationStatus.UNKNOWN),
    (Client(classic(), rules_status=403), EvaluationStatus.UNKNOWN),
    (Client(classic(), branch_status=404), EvaluationStatus.UNKNOWN),
])
def test_conservative_classic_and_access_cases(client, expected):
    assert outcome(client)[1] == expected


def test_ruleset_with_required_review_and_no_bypass():
    rule = {"type": "pull_request", "parameters": {"required_approving_review_count": 1}, "ruleset_id": 9, "ruleset_source_type": "Repository", "ruleset_source": "owner/repo"}
    client = Client((200, {"required_pull_request_reviews": None}), [rule], details())
    assert outcome(client)[1] == EvaluationStatus.PASS


def test_verified_ruleset_can_establish_pass_without_classic_protection():
    rule = {"type": "pull_request", "parameters": {"required_approving_review_count": 1}, "ruleset_id": 9, "ruleset_source_type": "Repository", "ruleset_source": "owner/repo"}
    rule_details = details()
    client = Client((404, None), [rule], rule_details, branch_data={"protected": True}, probe=(200, {"enabled": True}))
    _, evidence = collect_effective_policy(client, "owner", "repo", {"Authorization": "Bearer test"})
    assert evaluate_effective_branch(evidence) == EvaluationStatus.PASS
    assert outcome(Client((403, None), [rule], rule_details, branch_data={"protected": True}))[1] == EvaluationStatus.UNKNOWN


def test_ruleset_bypass_or_inaccessible_details_are_unknown():
    rule = {"type": "pull_request", "parameters": {"required_approving_review_count": 1}, "ruleset_id": 9, "ruleset_source_type": "Repository", "ruleset_source": "owner/repo"}
    for rule_details in (details([{"actor_id": 1}]), details(enforcement="disabled"), details(id=10), details(target="tag"), (403, None)):
        assert outcome(Client((200, {"required_pull_request_reviews": None}), [rule], rule_details))[1] == EvaluationStatus.UNKNOWN


def test_multiple_rules_with_later_review_policy_are_combined():
    common = {"ruleset_id": 9, "ruleset_source_type": "Repository", "ruleset_source": "owner/repo"}
    rules = [{"type": "deletion"}, {**common, "type": "pull_request", "parameters": {"required_approving_review_count": 1}}]
    assert outcome(Client((200, {"required_pull_request_reviews": None}), rules, details()))[1] == EvaluationStatus.PASS


def test_incomplete_ruleset_parameters_do_not_become_fail():
    rule = {"type": "pull_request", "parameters": {}, "ruleset_id": 9, "ruleset_source_type": "Repository", "ruleset_source": "owner/repo"}
    assert outcome(Client((200, {"required_pull_request_reviews": None}), [rule], (200, {"bypass_actors": []})))[1] == EvaluationStatus.UNKNOWN


def test_unknown_rule_type_does_not_prove_absence():
    assert outcome(Client((200, {"required_pull_request_reviews": None}), [{"type": "future_rule"}]))[1] == EvaluationStatus.UNKNOWN


def test_branch_response_must_identify_requested_default_branch():
    assert outcome(Client(classic(), branch_data={"name": "other"}))[1] == EvaluationStatus.UNKNOWN


def test_organization_ruleset_identity_and_source_are_checked():
    rule = {"type": "pull_request", "parameters": {"required_approving_review_count": 1}, "ruleset_id": 9, "ruleset_source_type": "Organization", "ruleset_source": "owner"}
    client = Client((200, {"required_pull_request_reviews": None}), [rule], details(source="owner", source_type="Organization"))
    assert outcome(client)[1] == EvaluationStatus.PASS
    assert "/orgs/owner/rulesets/9" in client.paths
    invalid = Client((200, {"required_pull_request_reviews": None}), [rule], details(source="different", source_type="Organization"))
    assert outcome(invalid)[1] == EvaluationStatus.UNKNOWN


def test_ruleset_from_another_organization_does_not_prove_protection():
    rule = {"type": "pull_request", "parameters": {"required_approving_review_count": 1}, "ruleset_id": 9, "ruleset_source_type": "Organization", "ruleset_source": "other-org"}
    client = Client((200, {"required_pull_request_reviews": None}), [rule], details(source="other-org", source_type="Organization"))
    assert outcome(client)[1] == EvaluationStatus.UNKNOWN
    assert "/orgs/other-org/rulesets/9" not in client.paths


@pytest.mark.parametrize("details_response", [
    (403, None),
    (404, None),
    details(source="owner", source_type="Organization", bypass_actors=None),
    details(source="owner", source_type="Organization", bypass_actors=[{"actor_id": 1, "actor_type": "Team"}]),
])
def test_inherited_ruleset_with_unavailable_bypass_is_unknown(details_response):
    rule = {"type": "pull_request", "parameters": {"required_approving_review_count": 1}, "ruleset_id": 9, "ruleset_source_type": "Organization", "ruleset_source": "owner"}
    client = Client((200, {"required_pull_request_reviews": None}), [rule], details_response)
    assert outcome(client)[1] == EvaluationStatus.UNKNOWN


@pytest.mark.parametrize("denied", ["repo", "branch", "classic", "rules", "organization"])
def test_sso_access_denial_at_any_required_stage_is_unknown(denied):
    rule = {"type": "pull_request", "parameters": {"required_approving_review_count": 1}, "ruleset_id": 9, "ruleset_source_type": "Organization", "ruleset_source": "owner"}
    client = Client(
        (403, None) if denied == "classic" else (200, {"required_pull_request_reviews": None}),
        [rule], (403, None) if denied == "organization" else details(source="owner", source_type="Organization"),
        repo_status=403 if denied == "repo" else 200,
        branch_status=403 if denied == "branch" else 200,
        rules_status=403 if denied == "rules" else 200,
    )
    assert outcome(client)[1] == EvaluationStatus.UNKNOWN


def test_account_admin_metadata_does_not_prove_token_scope():
    client = Client((404, None), branch_data={"protected": False}, permissions={"admin": True})
    _, evidence = collect_effective_policy(client, "owner", "repo", {"Authorization": "Bearer test"})
    assert evaluate_effective_branch(evidence) == EvaluationStatus.UNKNOWN
    _, evidence = collect_effective_policy(client, "owner", "repo", {})
    assert evaluate_effective_branch(evidence) == EvaluationStatus.UNKNOWN
    for kwargs in ({"permissions": {"admin": False}}, {"permissions": None}, {"permissions": {"admin": True}, "branch_data": {}}, {"permissions": {"admin": True}, "branch_data": {"protected": False}, "rules_status": 403}):
        options = {"branch_data": {"protected": False}, **kwargs}
        _, evidence = collect_effective_policy(Client((404, None), **options), "owner", "repo", {"Authorization": "Bearer test"})
        assert evaluate_effective_branch(evidence) == EvaluationStatus.UNKNOWN


def test_404_with_positive_admin_read_probe_and_complete_rules_can_confirm_absence():
    client = Client((404, None), branch_data={"protected": False}, probe=(200, {"enabled": True}))
    _, evidence = collect_effective_policy(client, "owner", "repo", {"Authorization": "Bearer test"})
    assert evaluate_effective_branch(evidence) == EvaluationStatus.FAIL
    # A successful probe does not help when rules remain unreadable or the branch is inaccessible.
    for kwargs in ({"rules_status": 403}, {"branch_status": 404}, {"probe": (200, {})}, {"probe": (403, None)}):
        options = {"probe": (200, {"enabled": True}), **kwargs}
        _, evidence = collect_effective_policy(Client((404, None), **options), "owner", "repo", {"Authorization": "Bearer test"})
        assert evaluate_effective_branch(evidence) == EvaluationStatus.UNKNOWN


@pytest.mark.parametrize("branch_data,rules", [({"protected": True}, []), ({"protected": False}, [{"type": "deletion"}]), ({}, [])])
def test_404_conflicting_or_missing_branch_metadata_is_unknown(branch_data, rules):
    client = Client((404, None), rules, branch_data=branch_data, probe=(200, {"enabled": True}))
    _, evidence = collect_effective_policy(client, "owner", "repo", {"Authorization": "Bearer test"})
    assert evaluate_effective_branch(evidence) == EvaluationStatus.UNKNOWN


@pytest.mark.parametrize("error", [ValueError("Malformed JSON response from GitHub API"), TypeError("Expected JSON object from GitHub API")])
def test_malformed_upstream_object_is_unknown(error):
    client = Client(classic())
    def fail(path, headers):
        raise error
    client.get_json = fail
    assert outcome(client)[1] == EvaluationStatus.UNKNOWN


@pytest.mark.parametrize("rule_type", ["deletion", "non_fast_forward"])
def test_non_review_rule_only_with_verified_classic_absence_is_fail(rule_type):
    client = Client((404, None), [{"type": rule_type}], branch_data={"protected": True}, probe=(200, {"enabled": True}))
    _, evidence = collect_effective_policy(client, "owner", "repo", {"Authorization": "Bearer test"})
    assert evaluate_effective_branch(evidence) == EvaluationStatus.FAIL


def test_contradictory_branch_and_classic_signals_are_unknown():
    assert outcome(Client(classic(), branch_data={"protected": False}))[1] == EvaluationStatus.UNKNOWN
