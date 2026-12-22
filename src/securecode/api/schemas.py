import re

from typing import Literal

from pydantic import BaseModel, Field, field_validator

_GITHUB_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$")
_INVALID_BRANCH_FRAGMENT = re.compile(r"[\s~^:?*\[\\\\]")


class GitHubRepositoryRequest(BaseModel):
    """Shared, deliberately strict input contract for GitHub evaluations."""

    owner: str = Field(..., min_length=1, max_length=100, description="GitHub repository owner")
    repository: str = Field(..., min_length=1, max_length=100, description="GitHub repository name")

    @field_validator("owner", "repository")
    @classmethod
    def validate_github_name(cls, value: str) -> str:
        normalized = value.strip()
        if not _GITHUB_NAME.fullmatch(normalized):
            raise ValueError("Debe ser un identificador de GitHub válido, sin espacios ni rutas.")
        return normalized


class GitHubBranchRequest(GitHubRepositoryRequest):
    branch: str = Field(..., min_length=1, max_length=255, description="Branch to evaluate")

    @field_validator("branch")
    @classmethod
    def validate_branch(cls, value: str) -> str:
        normalized = value.strip()
        if (
            not normalized
            or normalized.startswith(("/", "."))
            or normalized.endswith(("/", ".", ".lock"))
            or ".." in normalized
            or "//" in normalized
            or _INVALID_BRANCH_FRAGMENT.search(normalized)
        ):
            raise ValueError("La rama indicada no cumple el formato permitido por GitHub.")
        return normalized

class GH001EvaluationRequest(GitHubBranchRequest):
    pass

class SourceResponse(BaseModel):
    type: str
    repository: str
    branch: str

class RuleResponse(BaseModel):
    id: str
    version: int

class EvidenceResponse(BaseModel):
    required_review_approvals: int | None
    dismiss_stale_reviews: bool | None
    hash: str

class EvaluationResponse(BaseModel):
    evaluation_id: str
    control_id: str
    rule: RuleResponse | None
    status: str
    source: SourceResponse
    evidence: EvidenceResponse
    collected_at: str
    evaluated_at: str
    explanation: dict[str, object] | None = None

class GH002EvaluationRequest(GitHubRepositoryRequest):
    pass

class GH002EvidenceResponse(BaseModel):
    default_branch: str
    protection_enabled: bool | None
    hash: str

class GH002EvaluationResponse(BaseModel):
    evaluation_id: str
    control_id: str
    rule: RuleResponse | None
    status: str
    source: SourceResponse
    evidence: GH002EvidenceResponse
    collected_at: str
    evaluated_at: str
    explanation: dict[str, object] | None = None


class GH002EvidenceV3Response(GH002EvidenceResponse):
    contract_version: str
    branch_exists: bool | None
    evidence_complete: bool | None
    pr_required: bool | None
    review_required: bool | None
    unbounded_bypass: bool | None


class GH002EvaluationV3Response(GH002EvaluationResponse):
    evidence: GH002EvidenceV3Response


class GH003EvaluationRequest(GitHubBranchRequest):
    pass


class GH003EvidenceResponse(BaseModel):
    branch: str
    required_signatures_enabled: bool | None
    hash: str


class GitHubBranchListResponse(BaseModel):
    default_branch: str
    branches: list[str]


class AdminFinanceSubscriptionRow(BaseModel):
    plan_id: str
    active_subscriptions: int
    billing_status: str = "non_billable"


class AdminFinanceEntitlementRow(BaseModel):
    record_type: Literal['subscription', 'trial']
    plan_id: str
    status: Literal['active', 'expired', 'future']
    count: int
    billing_status: Literal['non_billable', 'billable'] = 'non_billable'


class AdminFinanceResponse(BaseModel):
    period_start: str | None = None
    period_end: str | None = None
    currency: str = "CLP"
    data_source: str = "not_connected"
    confirmed_revenue_clp: int | None = None
    operating_costs_clp: int | None = None
    net_profit_clp: int | None = None
    active_non_billable_subscriptions: int
    subscriptions_by_plan: list[AdminFinanceSubscriptionRow]
    entitlement_summary: list[AdminFinanceEntitlementRow]
    entitlement_details: list[dict] = []
    commercial_subscriptions: list[dict] = []
    as_of: str
    note: str


class GH003EvaluationResponse(BaseModel):
    evaluation_id: str
    control_id: str
    rule: RuleResponse | None
    status: str
    source: SourceResponse
    evidence: GH003EvidenceResponse
    collected_at: str
    evaluated_at: str
    explanation: dict[str, object] | None = None
