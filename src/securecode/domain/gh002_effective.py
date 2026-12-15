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
