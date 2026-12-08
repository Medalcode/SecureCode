from securecode.api.normative_transparency import SCOPE_WARNING
from securecode.application.result_explanation import build_result_explanation


def test_historical_snapshot_drives_explanation():
    from securecode.models.gh001 import GH001Evidence
    evidence = GH001Evidence(required_review_approvals=2, dismiss_stale_reviews=True)
    snapshot = {"rule_id": "GH-001-RULE", "control_id": "GH-001", "version": 9,
                "allowlisted_fields": ["required_review_approvals"],
                "condition": {"field": "required_review_approvals", "operator": "GTE", "value": 3}}
    result = build_result_explanation(control_id="GH-001", rule_id="GH-001-RULE", rule_version=9,
                                      status="FAIL", evidence=evidence, evidence_hash=evidence.canonical_hash(),
                                      rule_snapshot=snapshot)
    assert result["reconstruction"]["computed_status"] == "FAIL"
    assert result["conditions"][0]["expected"] == 3
    assert result["conditions"][0]["expected_display"] == "Al menos 3"
    assert result["rule"]["historical_snapshot"] is True
from securecode.engine.types import EvaluationStatus
from securecode.models.gh001 import GH001Evidence
from securecode.models.gh003 import GH003Evidence
from securecode.models.gh002 import GH002Evidence


def test_structured_assessment_covers_each_control_and_unknown_limits():
    cases = [
        ("GH-001", GH001Evidence(required_review_approvals=None, dismiss_stale_reviews=True)),
        ("GH-002", GH002Evidence(default_branch="main", protection_enabled=None)),
        ("GH-003", GH003Evidence(branch="main", required_signatures_enabled=None)),
    ]
    for control, evidence in cases:
        result = build_result_explanation(control_id=control, rule_id=None, rule_version=None,
                                          status="UNKNOWN", evidence=evidence,
                                          evidence_hash=evidence.canonical_hash())
        assessment = result["assessment"]
        assert result["report_schema_version"] == "1.0"
        assert assessment["control_id"] == control
        assert assessment["scope"] and assessment["limitations"]
        assert assessment["condition_counts"]["UNKNOWN"] == 1
        assert assessment["unavailable_fields"]
        assert "no identifica la causa exacta" in assessment["unknown_detail"]
        assert result["rule"]["definition_source"] == "current_catalog"


def test_custom_rule_failure_description_uses_actual_condition():
    evidence = GH001Evidence(required_review_approvals=2, dismiss_stale_reviews=True)
    snapshot = {"rule_id": "custom", "control_id": "GH-001", "version": 2,
                "allowlisted_fields": ["required_review_approvals"],
                "condition": {"field": "required_review_approvals", "operator": "GTE", "value": 3}}
    result = build_result_explanation(control_id="GH-001", rule_id="custom", rule_version=2,
                                      status="FAIL", evidence=evidence, evidence_hash=evidence.canonical_hash(),
                                      rule_snapshot=snapshot)
    assert result["conditions"][0]["expected"] == 3
    assert result["assessment"]["condition_counts"]["FAIL"] == 1
    assert "< 2" not in result["summary"]["reason"]
    assert result["rule"]["definition_source"] == "historical_snapshot"


def test_gh001_pass_explanation_is_exact_and_traceable():
    evidence = GH001Evidence(required_review_approvals=2, dismiss_stale_reviews=True)
    explanation = build_result_explanation(
        control_id="GH-001",
        rule_id="GH-001-RULE",
        rule_version=1,
        status=EvaluationStatus.PASS,
        evidence=evidence,
        evidence_hash=evidence.canonical_hash(),
    )

    assert explanation["summary"]["status"] == "PASS"
    assert explanation["rule"]["expression"] == "required_review_approvals GTE 2 AND dismiss_stale_reviews EQ true"
    assert [condition["status"] for condition in explanation["conditions"]] == ["PASS", "PASS"]
    assert [control["id"] for control in explanation["normative_traceability"]["controls"]] == [
        "CM-3",
        "CM-3(1)",
        "CM-5(4)",
    ]
    assert explanation["normative_traceability"]["correspondence"] == "parcial"
    assert explanation["normative_traceability"]["disclaimer"] == SCOPE_WARNING
    assert explanation["evidence"]["integrity_valid"] is True
    assert explanation["reconstruction"]["consistent_with_stored_status"] is True


def test_gh001_fail_explains_each_violation_and_recommends_remediation():
    evidence = GH001Evidence(required_review_approvals=1, dismiss_stale_reviews=False)
    explanation = build_result_explanation(
        control_id="GH-001",
        rule_id="GH-001-RULE",
        rule_version=1,
        status=EvaluationStatus.FAIL,
        evidence=evidence,
        evidence_hash=evidence.canonical_hash(),
    )

    assert [condition["status"] for condition in explanation["conditions"]] == ["FAIL", "FAIL"]
    assert "aprobaciones" in explanation["summary"]["reason"].lower()
    recommendations = " ".join(explanation["recommendations"]).lower()
    assert "aprobaciones requeridas" in recommendations
    assert "descarte automático" in recommendations


def test_unknown_is_not_reported_as_fail():
    evidence = GH001Evidence(required_review_approvals=None, dismiss_stale_reviews=None)
    explanation = build_result_explanation(
        control_id="GH-001",
        rule_id="GH-001-RULE",
        rule_version=1,
        status=EvaluationStatus.UNKNOWN,
        evidence=evidence,
        evidence_hash=evidence.canonical_hash(),
    )

    assert explanation["summary"]["status"] == "UNKNOWN"
    assert "No equivale a FAIL" in explanation["summary"]["note"]
    assert [condition["status"] for condition in explanation["conditions"]] == ["UNKNOWN", "UNKNOWN"]
    assert any("permisos de lectura" in item for item in explanation["recommendations"])


def test_integrity_mismatch_warns_without_overriding_stored_status():
    evidence = GH001Evidence(required_review_approvals=2, dismiss_stale_reviews=True)
    explanation = build_result_explanation(
        control_id="GH-001",
        rule_id="GH-001-RULE",
        rule_version=1,
        status=EvaluationStatus.PASS,
        evidence=evidence,
        evidence_hash="0" * 64,
    )

    assert explanation["summary"]["status"] == "PASS"
    assert explanation["evidence"]["integrity_valid"] is False
    assert any("huella reconstruida" in warning.lower() for warning in explanation["reconstruction"]["warnings"])


def test_status_conflict_is_explicit_without_overriding_stored_status():
    evidence = GH001Evidence(required_review_approvals=1, dismiss_stale_reviews=False)
    explanation = build_result_explanation(
        control_id="GH-001",
        rule_id="GH-001-RULE",
        rule_version=1,
        status=EvaluationStatus.PASS,
        evidence=evidence,
        evidence_hash=evidence.canonical_hash(),
    )

    assert explanation["summary"]["status"] == "PASS"
    assert "ADVERTENCIA" in explanation["summary"]["reason"]
    assert "produce FAIL" in explanation["summary"]["reason"]
    assert any("No modificar el dictamen histórico" in item for item in explanation["recommendations"])
    assert explanation["reconstruction"]["consistent_with_stored_status"] is False


def test_gh003_nist_mapping_avoids_withdrawn_cm_5_3():
    evidence = GH003Evidence(branch="main", required_signatures_enabled=True)
    explanation = build_result_explanation(
        control_id="GH-003",
        rule_id="GH-003-RULE",
        rule_version=1,
        status=EvaluationStatus.PASS,
        evidence=evidence,
        evidence_hash=evidence.canonical_hash(),
    )

    controls = [control["id"] for control in explanation["normative_traceability"]["controls"]]
    assert controls == ["CM-14", "SI-7", "SI-7(1)", "SI-7(6)"]
    assert "CM-5(3)" not in controls
