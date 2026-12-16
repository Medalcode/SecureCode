"""Experimental v3 normalized GH-002 semantics, not wired to production routes."""

from dataclasses import dataclass

from securecode.engine.types import EvaluationStatus


@dataclass(frozen=True)
class EffectiveBranchEvidence:
    branch_exists: bool | None
    evidence_complete: bool | None
    pr_required: bool | None
    review_required: bool | None
    unbounded_bypass: bool | None

    def __post_init__(self) -> None:
        for value in (self.branch_exists, self.evidence_complete, self.pr_required, self.review_required, self.unbounded_bypass):
            if value is not None and type(value) is not bool:
                raise ValueError("Evidence must contain only booleans or None")


def evaluate_effective_branch(evidence: EffectiveBranchEvidence) -> EvaluationStatus:
    """Apply internal v3 policy; ambiguous bypass and incomplete evidence are UNKNOWN."""
    if evidence.branch_exists is not True or evidence.evidence_complete is not True:
        return EvaluationStatus.UNKNOWN
    if evidence.unbounded_bypass is not False:
        return EvaluationStatus.UNKNOWN
    if evidence.pr_required is None or evidence.review_required is None:
        return EvaluationStatus.UNKNOWN
    return EvaluationStatus.PASS if evidence.pr_required and evidence.review_required else EvaluationStatus.FAIL


def normalize_observed_review_policies(
    *, branch_exists: bool | None, classic_complete: bool, rulesets_complete: bool,
    classic_review_count: int | None, ruleset_review_counts: tuple[int, ...],
    unbounded_bypass: bool | None,
) -> EffectiveBranchEvidence:
    """Combine observed PR-policy thresholds; caller must verify source completeness.

    A nonnegative threshold represents a PR policy; zero requires no approvals.
    None for classic means no classic PR policy only when classic_complete is true.
    This function does not acquire GitHub data, determine permissions or inspect bypass.
    """
    if type(classic_complete) is not bool or type(rulesets_complete) is not bool:
        raise ValueError("Completeness indicators must be boolean")
    if not isinstance(ruleset_review_counts, tuple):
        raise ValueError("Ruleset counts must be a tuple")
    counts = ((classic_review_count,) if classic_review_count is not None else ()) + ruleset_review_counts
    if any(type(count) is not int or count < 0 for count in counts):
        raise ValueError("Review thresholds must be nonnegative integers")
    complete = classic_complete and rulesets_complete
    return EffectiveBranchEvidence(
        branch_exists=branch_exists,
        evidence_complete=complete,
        pr_required=bool(counts) if complete else None,
        review_required=any(count >= 1 for count in counts) if complete else None,
        unbounded_bypass=unbounded_bypass,
    )
