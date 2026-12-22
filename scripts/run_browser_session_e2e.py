import os
import secrets
import socket
import tempfile
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

os.environ["APP_ENV"] = "test"
os.environ["JWT_SECRET_KEY"] = secrets.token_urlsafe(48)
os.environ["JWT_ALGORITHM"] = "HS256"
os.environ["JWT_ACCESS_TOKEN_EXPIRE_MINUTES"] = "60"
_E2E_DIR = Path(tempfile.mkdtemp(prefix="securecode-browser-e2e-"))
os.environ["DATABASE_URL"] = f"sqlite:///{_E2E_DIR / 'app.db'}"

import uvicorn
from playwright.sync_api import sync_playwright
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from securecode.adapters.postgres.models import Base, EnterpriseTrial, Organization, OrganizationMembership, User, UserSubscription
from securecode.api.app import app
from securecode.api.security import hash_password

_USERNAME = "browser.e2e@example.com"
_PASSWORD = secrets.token_urlsafe(16) + 'Aa1!'


def _seed_user() -> None:
    engine = create_engine(os.environ["DATABASE_URL"])
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    session.add(User(
        id=uuid4(),
        username=_USERNAME,
        password_hash=hash_password(_PASSWORD),
        active=True,
        role="platform_admin",
        created_at=datetime.now(UTC),
    ))
    analyst = User(id=uuid4(), username='archive.browser@example.com', password_hash=hash_password(_PASSWORD), active=True, role='analyst', created_at=datetime.now(UTC))
    session.add(analyst)
    now = datetime.now(UTC)
    session.add(UserSubscription(user_id=analyst.id, plan_id='pro', started_at=now - timedelta(days=60), expires_at=now - timedelta(days=30), last_changed_at=now - timedelta(days=60)))
    organization = Organization(id=uuid4(), name='Browser trial', created_at=now)
    session.add(organization)
    owner = User(id=uuid4(), username='commercial.browser@example.com', password_hash=hash_password(_PASSWORD), active=True, role='organization_owner', created_at=now)
    session.add(owner)
    session.add(OrganizationMembership(id=uuid4(), organization_id=organization.id, user_id=owner.id, role='organization_owner', created_at=now))
    session.add(EnterpriseTrial(id=uuid4(), organization_id=organization.id, starts_at=now - timedelta(days=40), expires_at=now - timedelta(days=26), created_at=now - timedelta(days=40)))
    session.commit()
    session.close()
    engine.dispose()


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def main() -> None:
    _seed_user()
    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 15
    while not server.started and time.time() < deadline:
        time.sleep(0.05)
    if not server.started:
        raise RuntimeError("El servidor E2E no inició")

    base_url = f"http://127.0.0.1:{port}"
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            context = browser.new_context()
            page = context.new_page()
            errors: list[str] = []
            page.on("pageerror", lambda error: errors.append(str(error)))

            page.goto(f"{base_url}/app")
            assert page.evaluate("localStorage.getItem('securecode_token')") is None

            page.click("#btnOpenLogin")
            page.fill("#authUsername", _USERNAME)
            page.fill("#authPassword", _PASSWORD)
            with page.expect_response(
                lambda response: response.url.endswith("/api/v1/auth/session")
                and response.request.method == "POST"
            ) as login_info:
                page.click("#loginForm button[type='submit']")
            assert login_info.value.status == 200

            page.wait_for_function(
                "() => { const button = document.getElementById('btnLogout'); return button && !button.hidden; }"
            )
            assert page.evaluate("localStorage.getItem('securecode_token')") is None
            assert page.evaluate("document.querySelector('#userProfileName').textContent") == _USERNAME
            page.fill('#historyStart', '2026-01-01')
            page.fill('#historyEnd', '2026-12-31')
            with page.expect_response(lambda response: '/api/v1/evaluations/history?' in response.url and 'start=' in response.url) as history_info:
                page.click('#historyFilter button[type="submit"]')
            assert history_info.value.status == 200
            page.click('#historyClear')
            assert page.locator('.top-header #btnOpenLogin').is_visible()
            assert page.evaluate("() => { const e = document.querySelector('.content-area'); const before = document.querySelector('#btnOpenLogin').getBoundingClientRect().top; e.scrollTop = 300; return document.querySelector('#btnOpenLogin').getBoundingClientRect().top === before; }")

            page.route("**/api/v1/github/repositories/forgerb/SecureCode-GroundTruth/branches", lambda route: route.fulfill(json={"default_branch": "main", "branches": ["main", "feat/gh002-effective-oracle", "gt-experiment-unprotected"]}))
            page.fill("#repoInput", "forgerb/SecureCode-GroundTruth")
            page.wait_for_function("() => document.querySelectorAll('#branchOptions option').length === 3")
            page.fill("#branchInput", "gt-experiment-unprotected")
            assert page.input_value("#branchInput") == "gt-experiment-unprotected"
            page.click('[data-view="admin"]')
            assert page.locator('#adminSubmenu').is_visible()
            page.click('[data-admin-target="finance"]')
            page.wait_for_selector("#adminFinancePanel:not([hidden])")
            assert page.inner_text("#financeRevenue") == "No disponible"
            assert 'pro' in page.inner_text('#financeSubscriptionsBody').lower()
            assert 'Enterprise Trial' in page.inner_text('#financeSubscriptionsBody')
            assert page.locator('#financeSubscriptionsBody tr').count() == 2
            assert page.inner_text('#financeSubscriptionsBody').count('Vencido') == 2
            page.fill("#financeStart", "2026-01-01")
            page.fill("#financeEnd", "2026-12-31")
            with page.expect_response(lambda response: "/api/v1/admin/finance?" in response.url) as finance_info:
                page.click("#financeFilter button")
            assert finance_info.value.status == 200
            assert "period_start=2026-01-01" in finance_info.value.url
            assert context.request.get(f"{base_url}/api/v1/admin/finance/export?period_start=2026-01-01&period_end=2026-12-31").status == 200
            page.set_viewport_size({"width": 390, "height": 800})
            assert page.locator('#commercialSubscriptionForm').is_visible()
            assert page.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth")
            page.select_option('#commercialOwner', label='commercial.browser@example.com')
            page.fill('#commercialAmount', '25000')
            today = datetime.now(UTC).date()
            page.fill('#commercialStart', today.isoformat())
            page.fill('#commercialEnd', (today + timedelta(days=30)).isoformat())
            page.fill('#commercialDue', (today + timedelta(days=10)).isoformat())
            page.once('dialog', lambda dialog: dialog.accept())
            with page.expect_response(lambda response: response.url.endswith('/api/v1/admin/commercial-subscriptions') and response.request.method == 'POST') as commercial:
                page.click('#commercialSubscriptionForm button[type="submit"]')
            assert commercial.value.status == 201
            page.wait_for_function("() => document.querySelector('#commercialSubscriptionsBody').textContent.includes('commercial.browser@example.com')")
            assert '25.000' in page.inner_text('#commercialSubscriptionsBody')
            assert 'Facturable' in page.inner_text('#financeSubscriptionsBody')
            page.set_viewport_size({"width": 390, "height": 800})
            assert page.locator('.top-header #btnOpenLogin').is_visible()
            page.click('#btnToggleSidebar')
            page.click('[data-admin-target="users"]')
            assert page.locator('#adminUserManagement').is_visible()
            assert not page.locator('#adminFinancePanel').is_visible()
            row = page.locator('#adminUsersBody tr', has_text='archive.browser@example.com')
            assert 'Analista' in row.inner_text()
            page.once('dialog', lambda dialog: dialog.accept())
            row.locator('[data-action="archive"]').click()
            page.select_option('#adminStatusFilter', 'archived')
            archived_row = page.locator('#adminUsersBody tr', has_text='archive.browser@example.com')
            archived_row.wait_for()
            assert 'Eliminado' in archived_row.inner_text()
            page.once('dialog', lambda dialog: dialog.accept())
            archived_row.locator('[data-action="unarchive"]').click()
            page.select_option('#adminStatusFilter', 'inactive')
            page.locator('#adminUsersBody tr', has_text='archive.browser@example.com').wait_for()
            assert page.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth")
            page.set_viewport_size({"width": 1280, "height": 800})

            cookies = {cookie["name"]: cookie for cookie in context.cookies()}
            assert cookies["securecode_session"]["httpOnly"] is True
            assert cookies["securecode_session"]["sameSite"] == "Lax"
            assert cookies["securecode_csrf"]["httpOnly"] is False
            csrf_token = cookies["securecode_csrf"]["value"]

            unsafe_url = f"{base_url}/api/v1/auth/logout"
            without_csrf = context.request.post(unsafe_url, headers={"Origin": base_url})
            assert without_csrf.status == 403
            with_wrong_origin = context.request.post(
                unsafe_url,
                headers={"Origin": "https://evil.example", "X-CSRF-Token": csrf_token},
            )
            assert with_wrong_origin.status == 403

            with page.expect_response(
                lambda response: response.url.endswith("/api/v1/auth/logout")
                and response.request.method == "POST"
            ) as logout_info:
                page.click("#btnLogout")
            assert logout_info.value.status == 204
            page.wait_for_function(
                "() => { const button = document.getElementById('btnLogout'); return button && button.hidden; }"
            )
            assert context.request.get(f"{base_url}/api/v1/auth/me").status == 401
            page.click('#btnOpenLogin')
            page.fill('#authUsername', 'commercial.browser@example.com')
            page.fill('#authPassword', _PASSWORD)
            with page.expect_response(lambda response: response.url.endswith('/api/v1/auth/session') and response.request.method == 'POST') as owner_login:
                page.click('#loginForm button[type="submit"]')
            assert owner_login.value.status == 200
            page.wait_for_function("() => document.querySelector('#userProfileName').textContent === 'commercial.browser@example.com'")
            page.click('[data-view="organization"]')
            page.wait_for_selector('#organizationPanel:not([hidden])')
            page.fill('#organizationMemberUsername', 'manager.browser@example.com')
            page.select_option('#organizationMemberRole', 'organization_admin')
            page.fill('#organizationMemberPassword', _PASSWORD)
            with page.expect_response(lambda response: response.url.endswith('/api/v1/organization/members') and response.request.method == 'POST') as created_manager:
                page.click('#btnCreateOrganizationAnalyst')
            assert created_manager.value.status == 201
            page.wait_for_function("() => document.querySelector('#organizationMembersBody').textContent.includes('Administrador')")
            page.fill('#organizationMemberUsername', 'reader.browser@example.com')
            page.select_option('#organizationMemberRole', 'viewer')
            page.fill('#organizationMemberPassword', _PASSWORD)
            with page.expect_response(lambda response: response.url.endswith('/api/v1/organization/members') and response.request.method == 'POST') as created_viewer:
                page.click('#btnCreateOrganizationAnalyst')
            assert created_viewer.value.status == 201
            page.wait_for_function("() => document.querySelector('#organizationMembersBody').textContent.includes('Solo lectura')")
            page.click('#btnLogout')
            page.wait_for_function("() => document.querySelector('#btnLogout').hidden")
            page.click('#btnOpenLogin')
            page.fill('#authUsername', 'reader.browser@example.com')
            page.fill('#authPassword', _PASSWORD)
            with page.expect_response(lambda response: response.url.endswith('/api/v1/auth/session') and response.request.method == 'POST') as viewer_login:
                page.click('#loginForm button[type="submit"]')
            assert viewer_login.value.status == 200
            page.wait_for_function("() => document.querySelector('#userProfileName').textContent === 'reader.browser@example.com'")
            assert page.locator('#btnNewEval').is_hidden()
            assert page.locator('#evaluatorForm').is_hidden()
            assert page.locator('[data-view="organization"]').is_hidden()
            assert page.locator('[data-view="usage"]').is_hidden()
            assert page.locator('[data-view="subscription"]').is_hidden()
            page.set_viewport_size({'width': 390, 'height': 800})
            assert page.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth")
            page.set_viewport_size({'width': 1280, 'height': 800})
            page.click('#btnLogout')
            page.wait_for_function("() => document.querySelector('#btnLogout').hidden")
            page.click('#btnOpenLogin')
            page.fill('#authUsername', 'manager.browser@example.com')
            page.fill('#authPassword', _PASSWORD)
            with page.expect_response(lambda response: response.url.endswith('/api/v1/auth/session') and response.request.method == 'POST') as manager_login:
                page.click('#loginForm button[type="submit"]')
            assert manager_login.value.status == 200
            page.wait_for_function("() => document.querySelector('#userProfileName').textContent === 'manager.browser@example.com'")
            assert page.locator('[data-view="usage"]').is_hidden()
            assert page.locator('[data-view="subscription"]').is_hidden()
            page.click('[data-view="organization"]')
            page.wait_for_selector('#organizationPanel:not([hidden])')
            assert page.locator('#organizationAdminRoleOption').is_hidden()
            assert not errors, errors
            browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=10)

    print(f"E2E navegador OK: {_E2E_DIR}")


if __name__ == "__main__":
    main()
