"""Contract tests for experimental v3 acquisition; all upstream responses simulated."""
import pytest
from securecode.adapters.github_effective_v3 import collect_effective_policy
from securecode.domain.gh002_effective import evaluate_effective_branch
from securecode.engine.types import EvaluationStatus


class Client:
    def __init__(self, classic, rules=None, details=None, repo_status=200, branch_status=200, rules_status=200):
        self.classic, self.rules, self.details = classic, rules or [], details
        self.repo_status, self.branch_status, self.rules_status = repo_status, branch_status, rules_status

    def get_json(self, path, headers):
        if path.endswith("/protection"):
            return self.classic
        if "/rulesets/" in path:
            return self.details if self.details is not None else (404, None)
        if "/branches/" in path:
            return self.branch_status, {}
        return self.repo_status, {"default_branch": "main"}

    def get_json_list(self, path, headers):
        return self.rules_status, self.rules if self.rules_status == 200 else None


def classic(count=1, admins=True):
    return (200, {"required_pull_request_reviews": {"required_approving_review_count": count}, "enforce_admins": {"enabled": admins}})


def outcome(client):
    branch, evidence = collect_effective_policy(client, "owner", "repo", {})
    return branch, evaluate_effective_branch(evidence)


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
    client = Client((200, {"required_pull_request_reviews": None}), [rule], (200, {"enforcement": "active", "bypass_actors": []}))
    assert outcome(client)[1] == EvaluationStatus.PASS


def test_ruleset_bypass_or_inaccessible_details_are_unknown():
    rule = {"type": "pull_request", "parameters": {"required_approving_review_count": 1}, "ruleset_id": 9, "ruleset_source_type": "Repository", "ruleset_source": "owner/repo"}
    for details in ((200, {"enforcement": "active", "bypass_actors": [{"actor_id": 1}]}), (200, {"enforcement": "disabled", "bypass_actors": []}), (403, None)):
        assert outcome(Client((200, {"required_pull_request_reviews": None}), [rule], details))[1] == EvaluationStatus.UNKNOWN


def test_multiple_rules_with_later_review_policy_are_combined():
    common = {"ruleset_id": 9, "ruleset_source_type": "Repository", "ruleset_source": "owner/repo"}
    rules = [{"type": "deletion"}, {**common, "type": "pull_request", "parameters": {"required_approving_review_count": 1}}]
    assert outcome(Client((200, {"required_pull_request_reviews": None}), rules, (200, {"enforcement": "active", "bypass_actors": []})))[1] == EvaluationStatus.PASS


def test_incomplete_ruleset_parameters_do_not_become_fail():
    rule = {"type": "pull_request", "parameters": {}, "ruleset_id": 9, "ruleset_source_type": "Repository", "ruleset_source": "owner/repo"}
    assert outcome(Client((200, {"required_pull_request_reviews": None}), [rule], (200, {"bypass_actors": []})))[1] == EvaluationStatus.UNKNOWN


def test_unknown_rule_type_does_not_prove_absence():
    assert outcome(Client((200, {"required_pull_request_reviews": None}), [{"type": "future_rule"}]))[1] == EvaluationStatus.UNKNOWN
