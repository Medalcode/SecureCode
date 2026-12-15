"""Experimental normalized-domain behavior; no live adapter or API claims."""
import pytest
from securecode.domain.gh002_effective import EffectiveBranchEvidence, evaluate_effective_branch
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
