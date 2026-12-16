"""Experimental normalized-domain behavior; no live adapter or API claims."""
import pytest
from securecode.domain.gh002_effective import EffectiveBranchEvidence, evaluate_effective_branch, normalize_observed_review_policies
from securecode.engine.types import EvaluationStatus


@pytest.mark.parametrize("values,expected", [
    ((True, True, True, True, False), EvaluationStatus.PASS),
    ((True, True, True, False, False), EvaluationStatus.FAIL),
    ((True, True, False, False, False), EvaluationStatus.FAIL),
    ((False, True, False, False, False), EvaluationStatus.UNKNOWN),
    ((True, False, True, True, False), EvaluationStatus.UNKNOWN),
    ((True, True, True, True, True), EvaluationStatus.UNKNOWN),
    ((True, True, True, True, None), EvaluationStatus.UNKNOWN),
])
def test_effective_evidence(values, expected):
    assert evaluate_effective_branch(EffectiveBranchEvidence(*values)) == expected


def test_no_implicit_coercion():
    with pytest.raises(ValueError):
        EffectiveBranchEvidence(1, True, True, True, False)


@pytest.mark.parametrize("classic,rules,expected", [(1, (), EvaluationStatus.PASS), (None, (1,), EvaluationStatus.PASS), (0, (), EvaluationStatus.FAIL), (None, (), EvaluationStatus.FAIL), (0, (0, 1), EvaluationStatus.PASS)])
def test_combine_observed_classic_and_ruleset_thresholds(classic, rules, expected):
    evidence = normalize_observed_review_policies(branch_exists=True, classic_complete=True, rulesets_complete=True,
                                                   classic_review_count=classic, ruleset_review_counts=rules, unbounded_bypass=False)
    assert evaluate_effective_branch(evidence) == expected


def test_incomplete_pagination_or_unverified_bypass_is_unknown():
    evidence = normalize_observed_review_policies(branch_exists=True, classic_complete=True, rulesets_complete=False,
                                                   classic_review_count=1, ruleset_review_counts=(), unbounded_bypass=None)
    assert evaluate_effective_branch(evidence) == EvaluationStatus.UNKNOWN


@pytest.mark.parametrize("value", [-1, True, "1"])
def test_invalid_thresholds_are_rejected(value):
    with pytest.raises(ValueError):
        normalize_observed_review_policies(branch_exists=True, classic_complete=True, rulesets_complete=True,
                                           classic_review_count=value, ruleset_review_counts=(), unbounded_bypass=False)
