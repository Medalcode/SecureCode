import hashlib
import json
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class GH002Evidence:
    default_branch: str
    protection_enabled: bool | None
    
    def canonical_hash(self) -> str:
        """
        Produce a deterministic SHA-256 hash of the evidence.
        """
        payload = {
            "control": "GH-002",
            "default_branch": self.default_branch,
            "protection_enabled": self.protection_enabled
        }
        canonical_json = json.dumps(payload, sort_keys=True, separators=(',', ':'))
        return hashlib.sha256(canonical_json.encode('utf-8')).hexdigest()


@dataclass(frozen=True)
class GH002EvidenceV3(GH002Evidence):
    """Versioned evidence; historical GH002Evidence hashes remain unchanged."""
    branch_exists: bool | None
    evidence_complete: bool | None
    pr_required: bool | None
    review_required: bool | None
    unbounded_bypass: bool | None
    contract_version: str = "3.0"

    def __post_init__(self) -> None:
        from securecode.domain.gh002_effective import EffectiveBranchEvidence, evaluate_effective_branch
        if self.contract_version != "3.0":
            raise ValueError("Unsupported GH-002 evidence contract")
        facts = EffectiveBranchEvidence(self.branch_exists, self.evidence_complete, self.pr_required, self.review_required, self.unbounded_bypass)
        result = evaluate_effective_branch(facts).value
        expected = {"PASS": True, "FAIL": False, "UNKNOWN": None}[result]
        if self.protection_enabled is not expected:
            raise ValueError("GH-002 v3 summary conflicts with normalized evidence")
        if self.branch_exists is True and (not isinstance(self.default_branch, str) or not self.default_branch.strip()):
            raise ValueError("An existing branch requires an identifier")

    def canonical_hash(self) -> str:
        payload = {"control": "GH-002", **asdict(self)}
        canonical_json = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical_json.encode("utf-8")).hexdigest()
