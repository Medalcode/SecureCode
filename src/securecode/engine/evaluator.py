"""Deterministic rule evaluator facade."""
import json
import os
from pathlib import Path

from securecode.engine.executor import evaluate_rule
from securecode.engine.types import EvaluationStatus
from securecode.models.gh001 import GH001Evidence
from securecode.models.gh002 import GH002Evidence
from securecode.models.gh003 import GH003Evidence
from securecode.models.rules import RuleDefinition

_PACKAGED_RULES_DIR = Path(__file__).resolve().parent.parent / "rules"


def get_rules_directory() -> Path:
    """Resolve an explicit rules directory or the catalog shipped with the package."""
    configured = os.environ.get("SECURECODE_RULES_DIR")
    return Path(configured).expanduser().resolve() if configured else _PACKAGED_RULES_DIR

def _load_rule_definition(rule_path: str) -> RuleDefinition:
    """Read the current definition for each evaluation."""
    with Path(rule_path).open("r", encoding="utf-8") as f:
        return RuleDefinition(**json.load(f))


def get_rule_definition(rule_file: str) -> RuleDefinition:
    """Load the rule from the configured directory."""
    return _load_rule_definition(str(get_rules_directory() / rule_file))

def evaluate_gh001(evidence: GH001Evidence | None, rule_definition: RuleDefinition | None = None) -> EvaluationStatus:
    """Evaluate GH-001 using canonical rule configuration."""
    rule_def = rule_definition or get_rule_definition("GH-001.json")
    return evaluate_rule(rule_def, evidence)

def evaluate_gh002(evidence: GH002Evidence | None, rule_definition: RuleDefinition | None = None) -> EvaluationStatus:
    """Evaluate GH-002 using canonical rule configuration."""
    if evidence is None or not isinstance(evidence.default_branch, str) or not evidence.default_branch.strip():
        return EvaluationStatus.UNKNOWN
    rule_def = rule_definition or get_rule_definition("GH-002.json")
    return evaluate_rule(rule_def, evidence)


def evaluate_gh003(evidence: GH003Evidence | None, rule_definition: RuleDefinition | None = None) -> EvaluationStatus:
    """Evaluate whether GitHub enforces signed commits on the chosen branch."""
    rule_def = rule_definition or get_rule_definition("GH-003.json")
    return evaluate_rule(rule_def, evidence)
