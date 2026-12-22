from datetime import UTC, datetime, timedelta
from uuid import uuid4

from securecode.adapters.postgres.models import Organization, OrganizationMembership, User
from securecode.api.app import app
from securecode.api.dependencies import get_db_session
from tests.api.test_admin_http import admin_client
from tests.conftest import issue_access_token


def test_commercial_registration_and_finance(admin_client):
    client, headers = admin_client
    session = app.dependency_overrides[get_db_session]()
    owner = User(id=uuid4(), username='commercial@example.com', password_hash='test', active=True,
                 role='organization_owner', created_at=datetime.now(UTC))
    session.add(owner)
    org = Organization(id=uuid4(), name='Commercial Test', created_at=datetime.now(UTC))
    session.add(org)
    session.add(OrganizationMembership(id=uuid4(), organization_id=org.id, user_id=owner.id, role='organization_owner', created_at=datetime.now(UTC)))
    session.commit()
    today = datetime.now(UTC).date()
    data = {'user_id': str(owner.id), 'plan_id': 'pro', 'amount_clp': 25000,
            'starts_on': today.isoformat(), 'ends_on': (today + timedelta(days=30)).isoformat(),
            'next_due_on': (today + timedelta(days=10)).isoformat()}
    assert client.post('/api/v1/admin/commercial-subscriptions', json=data).status_code == 401
    owner_headers = {'Authorization': f'Bearer {issue_access_token(session, owner.id)}'}
    assert client.post('/api/v1/admin/commercial-subscriptions', headers=owner_headers, json=data).status_code == 403
    assert client.get('/api/v1/admin/finance', headers=owner_headers).status_code == 403
    assert client.get('/api/v1/admin/finance/export', headers=owner_headers).status_code == 403
    assert client.post('/api/v1/admin/commercial-subscriptions', headers=headers, json={**data, 'amount_clp': 0}).status_code == 422
    assert client.post('/api/v1/admin/commercial-subscriptions', headers=headers, json={**data, 'next_due_on': (today + timedelta(days=31)).isoformat()}).status_code == 422
    future = (today + timedelta(days=1)).isoformat()
    assert client.post('/api/v1/admin/commercial-subscriptions', headers=headers, json={**data, 'starts_on': future}).status_code == 422
    result = client.post('/api/v1/admin/commercial-subscriptions', headers=headers, json=data)
    assert result.status_code == 201, result.text
    assert client.post('/api/v1/admin/commercial-subscriptions', headers=headers, json=data).status_code == 409
    owner_subscription = client.get('/api/v1/subscription', headers=owner_headers).json()
    assert owner_subscription['billing_mode'] == 'commercial_billable'
    assert owner_subscription['can_change'] is False
    assert client.patch('/api/v1/subscription', headers=owner_headers, json={'plan_id': 'premium', 'confirmation': True}).status_code == 409
    result = client.get('/api/v1/admin/finance', headers=headers).json()
    assert result['confirmed_revenue_clp'] is None
    assert result['commercial_subscriptions'][0]['amount_clp'] == 25000
    assert result['commercial_subscriptions'][0]['next_due_on'] == data['next_due_on']
    assert any(r['billing_status'] == 'billable' and r['plan_id'] == 'pro' for r in result['entitlement_summary'])
    assert '25000' in client.get('/api/v1/admin/finance/export', headers=headers).text
    assert not client.get('/api/v1/admin/finance', headers=headers, params={'period_start': '2100-01-01'}).json()['commercial_subscriptions']
