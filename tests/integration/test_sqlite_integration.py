import pytest
from uuid import uuid4
from datetime import datetime, timezone

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from securecode.adapters.postgres.models import Base, EvaluationRecord
from securecode.adapters.postgres.repository import PostgresEvaluationRepository
from securecode.models.gh001 import GH001Evidence
from securecode.models.gh002 import GH002Evidence, GH002EvidenceV3
from securecode.models.gh003 import GH003Evidence
from securecode.engine.evaluator import EvaluationStatus

@pytest.fixture
def session():
    """Provides an in-memory SQLite database session for repository testing."""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()
    engine.dispose()

@pytest.fixture
def repo(session):
    return PostgresEvaluationRepository(session)

def test_persist_and_retrieve_pass(repo):
    eval_id = uuid4()
    ev_id = uuid4()
    evidence = GH001Evidence(required_review_approvals=2, dismiss_stale_reviews=True)
    
    repo.save_gh001_evaluation(
        evaluation_id=eval_id,
        evidence_id=ev_id,
        evidence=evidence,
        status=EvaluationStatus.PASS,
        source_repository="owner/repo",
        source_branch="main",
        collected_at=datetime.now(timezone.utc),
        evaluated_at=datetime.now(timezone.utc),
        rule_snapshot={"rule_id": "GH-001-RULE", "version": 1}
    )
    
    persisted = repo.get_evaluation(eval_id)
    assert persisted is not None
    assert persisted.status == EvaluationStatus.PASS
    assert persisted.control_id == "GH-001"
    assert persisted.reconstructed_evidence == evidence
    assert persisted.rule_snapshot == {"rule_id": "GH-001-RULE", "version": 1}

def test_persist_and_retrieve_fail(repo):
    eval_id = uuid4()
    ev_id = uuid4()
    evidence = GH001Evidence(required_review_approvals=0, dismiss_stale_reviews=False)
    
    repo.save_gh001_evaluation(
        evaluation_id=eval_id,
        evidence_id=ev_id,
        evidence=evidence,
        status=EvaluationStatus.FAIL,
        source_repository="owner/repo",
        source_branch="main",
        collected_at=datetime.now(timezone.utc),
        evaluated_at=datetime.now(timezone.utc)
    )
    
    persisted = repo.get_evaluation(eval_id)
    assert persisted is not None
    assert persisted.status == EvaluationStatus.FAIL
    assert persisted.reconstructed_evidence == evidence

def test_persist_and_retrieve_unknown(repo):
    eval_id = uuid4()
    evidence = GH001Evidence(required_review_approvals=None, dismiss_stale_reviews=None)
    
    repo.save_gh001_evaluation(
        evaluation_id=eval_id,
        evidence_id=uuid4(),
        evidence=evidence,
        status=EvaluationStatus.UNKNOWN,
        source_repository="owner/repo",
        source_branch="main",
        collected_at=datetime.now(timezone.utc),
        evaluated_at=datetime.now(timezone.utc)
    )
    
    persisted = repo.get_evaluation(eval_id)
    assert persisted is not None
    assert persisted.status == EvaluationStatus.UNKNOWN
    assert persisted.reconstructed_evidence == evidence


def test_persist_and_retrieve_gh002(repo):
    evaluation_id = uuid4()
    evidence = GH002Evidence(default_branch="main", protection_enabled=True)

    repo.save_gh002_evaluation(
        evaluation_id=evaluation_id,
        evidence_id=uuid4(),
        evidence=evidence,
        status=EvaluationStatus.PASS,
        source_repository="owner/repo",
        source_branch="main",
        collected_at=datetime.now(timezone.utc),
        evaluated_at=datetime.now(timezone.utc),
    )

    persisted = repo.get_evaluation(evaluation_id)
    assert persisted is not None
    assert persisted.control_id == "GH-002"
    assert persisted.reconstructed_evidence == evidence


@pytest.mark.parametrize("summary,exists,complete,pr,review,bypass,status", [
    (True, True, True, True, True, False, EvaluationStatus.PASS),
    (False, True, True, False, False, False, EvaluationStatus.FAIL),
    (None, True, False, None, None, None, EvaluationStatus.UNKNOWN),
])
def test_persist_and_retrieve_gh002_v3(repo, summary, exists, complete, pr, review, bypass, status):
    evaluation_id = uuid4()
    evidence = GH002EvidenceV3(default_branch="main", protection_enabled=summary, branch_exists=exists,
                               evidence_complete=complete, pr_required=pr, review_required=review, unbounded_bypass=bypass)
    repo.save_gh002_evaluation(evaluation_id=evaluation_id, evidence_id=uuid4(), evidence=evidence, status=status,
                               source_repository="owner/repo", source_branch="main",
                               collected_at=datetime.now(timezone.utc), evaluated_at=datetime.now(timezone.utc))
    restored = repo.get_evaluation(evaluation_id).reconstructed_evidence
    assert restored == evidence
    assert restored.canonical_hash() == evidence.canonical_hash()


def test_gh002_v3_rejects_inconsistent_summary():
    with pytest.raises(ValueError):
        GH002EvidenceV3(default_branch="main", protection_enabled=True, branch_exists=True,
                        evidence_complete=False, pr_required=True, review_required=True, unbounded_bypass=None)


def test_persist_and_retrieve_gh003(repo):
    evaluation_id = uuid4()
    evidence = GH003Evidence(branch="release/2026", required_signatures_enabled=False)

    repo.save_gh003_evaluation(
        evaluation_id=evaluation_id,
        evidence_id=uuid4(),
        evidence=evidence,
        status=EvaluationStatus.FAIL,
        source_repository="owner/repo",
        source_branch="release/2026",
        collected_at=datetime.now(timezone.utc),
        evaluated_at=datetime.now(timezone.utc),
    )

    persisted = repo.get_evaluation(evaluation_id)
    assert persisted is not None
    assert persisted.control_id == "GH-003"
    assert persisted.reconstructed_evidence == evidence

def test_atomic_transaction_rollback(repo, session):
    """Test that a failure during persistence rolls back the transaction."""
    eval_id = uuid4()
    evidence = GH001Evidence(required_review_approvals=2, dismiss_stale_reviews=True)
    
    # Save normally first
    repo.save_gh001_evaluation(
        evaluation_id=eval_id,
        evidence_id=uuid4(),
        evidence=evidence,
        status=EvaluationStatus.PASS,
        source_repository="owner/repo",
        source_branch="main",
        collected_at=datetime.now(timezone.utc),
        evaluated_at=datetime.now(timezone.utc)
    )
    
    # Attempting to save again with the SAME evaluation_id should violate PK constraint
    # causing an atomic rollback.
    with pytest.raises(RuntimeError):
        repo.save_gh001_evaluation(
            evaluation_id=eval_id,
            evidence_id=uuid4(),
            evidence=evidence,
            status=EvaluationStatus.FAIL,
            source_repository="owner/repo",
            source_branch="main",
            collected_at=datetime.now(timezone.utc),
            evaluated_at=datetime.now(timezone.utc)
        )
        
    # Prove no partial state exists from the failed transaction
    count = session.query(EvaluationRecord).filter_by(status="FAIL").count()
    assert count == 0
