"""A protection state cannot be attributed to an unidentified default branch."""

import pytest

from securecode.engine.evaluator import EvaluationStatus, evaluate_gh002
from securecode.models.gh002 import GH002Evidence


@pytest.mark.parametrize("branch", ["", " ", None])
@pytest.mark.parametrize("protection", [True, False, None])
def test_missing_branch_is_unknown(branch, protection):
    assert evaluate_gh002(GH002Evidence(default_branch=branch, protection_enabled=protection)) == EvaluationStatus.UNKNOWN


@pytest.mark.parametrize("protection,expected", [(True, EvaluationStatus.PASS), (False, EvaluationStatus.FAIL), (None, EvaluationStatus.UNKNOWN)])
def test_known_branch_retains_three_state_semantics(protection, expected):
    assert evaluate_gh002(GH002Evidence(default_branch="main", protection_enabled=protection)) == expected
