"""Optional race test against an explicitly supplied, disposable PostgreSQL DB."""
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func
from sqlalchemy.orm import sessionmaker

from securecode.adapters.postgres.models import Base, CommercialSubscription, Organization, OrganizationMembership, User
from securecode.api.app import app
from securecode.api.dependencies import get_db_session
from tests.conftest import issue_access_token


@pytest.mark.skipif(not os.getenv('COMMERCIAL_TEST_DATABASE_URL'), reason='Requires disposable PostgreSQL test database')
def test_simultaneous_registrations_create_one_commitment(monkeypatch):
    monkeypatch.setenv('JWT_SECRET_KEY', 'test-secret-key-that-is-at-least-32-bytes-long')
    engine = create_engine(os.environ['COMMERCIAL_TEST_DATABASE_URL'])
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    now = datetime.now(UTC)
    admin = User(id=uuid4(), username=f'{uuid4()}@example.test', password_hash='test', role='platform_admin', active=True, created_at=now)
    owner = User(id=uuid4(), username=f'{uuid4()}@example.test', password_hash='test', role='organization_owner', active=True, created_at=now)
    org = Organization(id=uuid4(), name=str(uuid4()), created_at=now)
    with sessions() as session:
        session.add_all([admin, owner, org])
        session.flush()
        session.add(OrganizationMembership(id=uuid4(), organization_id=org.id, user_id=owner.id, role='organization_owner', created_at=now))
        session.commit()
        token = issue_access_token(session, admin.id)
    def get_session():
        with sessions() as session:
            yield session
    app.dependency_overrides[get_db_session] = get_session
    day = now.date()
    payload = {'user_id': str(owner.id), 'plan_id': 'pro', 'amount_clp': 25000, 'starts_on': day.isoformat(),
               'ends_on': (day + timedelta(days=30)).isoformat(), 'next_due_on': (day + timedelta(days=10)).isoformat()}
    barrier = Barrier(2)
    def request():
        with TestClient(app) as client:
            barrier.wait(timeout=10)
            return client.post('/api/v1/admin/commercial-subscriptions', json=payload, headers={'Authorization': f'Bearer {token}'}).status_code
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            assert sorted(pool.map(lambda _: request(), range(2))) == [201, 409]
        with sessions() as session:
            assert session.query(func.count(CommercialSubscription.user_id)).filter(CommercialSubscription.user_id == owner.id).scalar() == 1
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
