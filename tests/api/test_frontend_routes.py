import re
from pathlib import Path

from fastapi.testclient import TestClient

from securecode.api.app import app

client = TestClient(app)

def test_public_home_serves_html():
    response = client.get("/")
    assert response.status_code == 200
    assert "text/html" in response.headers.get("content-type", "")
    assert response.headers.get("cache-control") == "no-store, max-age=0"
    assert "/static/public/site.css?v=20261120-normative-transparency" in response.text
    assert "Confianza técnica" in response.text
    assert "Seguridad verificable para tu ecosistema de ingeniería" in response.text
    assert "GitHub es la integración disponible hoy" in response.text
    assert "nuevos adaptadores" in response.text
    assert 'href="/app"' in response.text
    assert '/static/public/securecode-mark.svg' in response.text
    assert "Borrador académico" not in response.text


def test_console_shell_remains_available_at_app_route():
    response = client.get("/app")
    assert response.status_code == 200
    assert "text/html" in response.headers.get("content-type", "")
    assert response.headers.get("cache-control") == "no-store, max-age=0"
    assert 'href="/" class="brand-badge"' in response.text
    assert 'aria-label="Ir a la página de inicio de SecureCode"' in response.text
    assert "/static/css/app.css?v=__SECURECODE_STATIC_ASSET_VERSION__" not in response.text
    assert re.search(r"/static/css/app\.css\?v=[0-9a-f]{12}", response.text)
    assert re.search(r"/static/js/app\.js\?v=[0-9a-f]{12}", response.text)
    assert "Enterprise Trial" in response.text
    assert "enterpriseTrialActivateForm" in response.text
    assert "SecureCode" in response.text
    assert "Evaluador de Controles" in response.text
    assert "Adaptador GitHub activo" in response.text
    assert "GitHub es la integración activa" in response.text
    assert "Evaluar en 3 pasos" in response.text
    assert 'id="evaluationProgress"' in response.text
    assert "¿Qué hará SecureCode?" in response.text
    assert 'id="clientSettingsForm"' in response.text
    assert 'id="subscriptionConfirmPanel"' in response.text
    assert 'id="finopsPanel"' in response.text
    assert 'data-view="management-report" data-title="Informe de Gestión" hidden' in response.text
    assert 'id="managementReportPanel" hidden' in response.text
    assert 'id="btnDownloadManagementReport"' in response.text
    assert 'id="authErrorAlert"' not in response.text
    assert 'id="createUserForm"' in response.text
    assert 'id="newUserPasswordConfirm"' in response.text
    assert 'id="passwordResetModal"' in response.text
    assert 'id="newAdminAcknowledgement"' in response.text
    assert 'id="organizationRepositoryAuthorizationForm"' in response.text
    assert 'id="repositoryAuthorizationForm"' not in response.text
    assert 'data-view="admin" data-title="Consola de Administración" aria-expanded="false" aria-controls="adminSubmenu" hidden' in response.text
    assert 'id="btnLogout" hidden' in response.text
    assert 'class="header-account" aria-label="Cuenta autenticada"' in response.text
    assert response.text.index('id="btnThemeToggle"') < response.text.index('class="header-account"')
    assert 'class="sidebar-footer"' not in response.text
    assert 'id="btnExportHistory" title="Exportar historial CSV" hidden' in response.text
    assert 'id="btnSubmitEval"' in response.text
    assert 'id="btnSubmitEval" disabled' not in response.text
    assert 'id="explanationPanel"' in response.text
    assert 'id="verificationChecks"' in response.text
    assert 'id="btnDownloadEvaluationPdf"' in response.text
    assert 'id="btnDownloadEvaluationJson"' in response.text
    assert 'id="explanationLimitations"' in response.text
    assert "Validación local verificada" in response.text


def test_public_information_and_legal_pages_are_available():
    for route in (
        "/nosotros",
        "/contacto",
        "/preguntas-frecuentes",
        "/legal/terminos",
        "/legal/privacidad",
        "/legal/cookies",
        "/legal/eula",
        "/legal/contratacion",
        "/legal/sla",
    ):
        response = client.get(route)
        assert response.status_code == 200
        assert '<meta name="viewport"' in response.text
        assert "SecureCode" in response.text
        if route.startswith("/legal/"):
            assert "Borrador académico" in response.text


def test_public_site_explains_extensibility_and_deeper_service_documents():
    about = client.get("/nosotros")
    faq = client.get("/preguntas-frecuentes")
    contact = client.get("/contacto")

    assert "Una plataforma preparada para integrarse" in about.text
    assert "GitHub es la única integración operativa" in about.text
    assert "¿SecureCode sirve sólo para GitHub?" in faq.text
    assert "¿Qué es un adaptador?" in faq.text
    assert "Canales que deben existir antes de operar comercialmente" in contact.text

    expected_sections = {
        "/legal/terminos": "Resultados y decisiones",
        "/legal/privacidad": "Conservación, acceso y proveedores",
        "/legal/cookies": "Finalidad y duración",
        "/legal/eula": "Restricciones",
        "/legal/contratacion": "Cancelación y reembolsos",
        "/legal/sla": "Incidentes y créditos",
    }
    for route, heading in expected_sections.items():
        assert heading in client.get(route).text


def test_unknown_legal_page_returns_not_found():
    assert client.get("/legal/no-existe").status_code == 404


def test_public_site_has_responsive_stylesheet():
    stylesheet = Path("src/securecode/static/public/site.css").read_text(encoding="utf-8")
    assert "@media (max-width: 760px)" in stylesheet
    assert ".feature-grid, .content-grid, .contact-layout, .split-section, .public-footer" in stylesheet


def test_api_source_has_no_known_mojibake_markers():
    source = Path("src/securecode/api/app.py").read_text(encoding="utf-8")
    assert "Ã" not in source
    assert "Â" not in source


def test_console_shell_has_no_inline_scripts_and_uses_theme_bootstrap():
    html = Path("src/securecode/static/index.html").read_text(encoding="utf-8")
    assert '<script src="/static/js/theme-init.js"></script>' in html
    assert re.search(r'<script src="/static/js/app\.js\?v=__SECURECODE_STATIC_ASSET_VERSION__"></script>', html)
    assert "<script>" not in html.replace('<script src="/static/js/theme-init.js"></script>', "").replace('<script src="/static/js/app.js?v=__SECURECODE_STATIC_ASSET_VERSION__"></script>', "")
    assert Path("src/securecode/static/js/theme-init.js").exists()


def test_admin_navigation_is_gated_by_the_server_validated_role():
    script = Path("src/securecode/static/js/app.js").read_text(encoding="utf-8")
    stylesheet = Path("src/securecode/static/css/app.css").read_text(encoding="utf-8")
    assert "function updateAdminAccess()" in script
    assert "return Boolean(state.csrfToken && state.accessRole === 'platform_admin');" in script
    assert "return Boolean(state.csrfToken && state.accessRole === 'organization_owner');" in script
    assert "const finopsNav = document.querySelector('.nav-item[data-view=\"usage\"]');" in script
    assert "const subscriptionNav = document.querySelector('.nav-item[data-view=\"subscription\"]');" in script
    assert "const settingsNav = document.querySelector('.nav-item[data-view=\"settings\"]');" in script
    assert "const managementReportNav = document.querySelector('.nav-item[data-view=\"management-report\"]');" in script
    assert "finopsNav.hidden = !ownerAllowed;" in script
    assert "subscriptionNav.hidden = !ownerAllowed;" in script
    assert "managementReportNav.hidden = !ownerAllowed;" in script
    assert "settingsNav.hidden = !authenticated || viewerOnly;" in script
    assert "if (item.dataset.view === 'admin' && !isPlatformAdmin()) return;" in script
    assert "id=\"registrationForm\"" in Path("src/securecode/static/index.html").read_text(encoding="utf-8")
    assert "id=\"organizationPanel\"" in Path("src/securecode/static/index.html").read_text(encoding="utf-8")
    assert "function clearAuthenticatedSession()" in script
    assert "function resetVisitorEvaluationState()" in script
    assert "repoInput.value = '';" in script
    assert "setEvaluatorFeedback();" in script
    assert "state.organizationMembers = [];" in script
    assert "state.organizationAuthorizations = [];" in script
    assert "function updateHistoryAccess()" in script
    assert "function updateEvaluatorAccess()" in script
    assert "function loadManagementReport()" in script
    assert "'/api/v1/management-report'" in script
    assert "function downloadManagementReport()" in script
    assert "function renderExplanation(data)" in script
    assert "function updateEvaluatorProgress()" in script
    assert "Paso 3 de 3 · Todo listo para evaluar y revisar la evidencia." in script
    assert "container.focus({ preventScroll: true });" in script
    assert "function downloadEvaluationPdf()" in script
    assert "/report.pdf" in script
    assert """if (!state.csrfToken) {
        setEvaluatorFeedback('Inicia sesión para ejecutar una evaluación y guardar su evidencia.', 'neutral');
        openAuthModal();
        return;
      }""" in script
    assert """btnSubmit?.addEventListener('click', (event) => {
      if (state.csrfToken) return;
      event.preventDefault();
      setEvaluatorFeedback('Inicia sesión para ejecutar una evaluación y guardar su evidencia.', 'neutral');
      openAuthModal();
    });""" in script
    assert "localStorage.removeItem('securecode_history');" in script
    assert "['undefined', 'null'].includes(repoInput.value.trim().toLowerCase())" in script
    assert "function normalizeOptionalRepository(value)" in script
    assert "const defaultRepository = normalizeOptionalRepository(settings.default_repository);" in script
    assert ".nav-item[hidden]" in stylesheet
    assert "display: none !important;" in stylesheet


def test_console_styles_share_the_public_design_tokens():
    stylesheet = Path("src/securecode/static/css/app.css").read_text(encoding="utf-8")
    assert "Sistema visual compartido con el sitio público" in stylesheet
    assert "--accent-primary: #0d8f7b;" in stylesheet
    assert "--bg-primary: light-dark(#fbfcf9, #081820);" in stylesheet
    assert ".content-area { background: radial-gradient" in stylesheet


def test_authenticated_profile_is_a_single_responsive_header_component():
    html = Path("src/securecode/static/index.html").read_text(encoding="utf-8")
    stylesheet = Path("src/securecode/static/css/app.css").read_text(encoding="utf-8")
    script = Path("src/securecode/static/js/app.js").read_text(encoding="utf-8")

    assert html.count('id="userProfileName"') == 1
    assert html.count('id="userProfileRole"') == 1
    assert html.count('id="userAvatarInitial"') == 1
    assert html.count('id="btnLogout"') == 1
    assert 'class="sidebar-footer"' not in html
    assert ".header-account" in stylesheet
    assert ".header-account .user-role { display: none; }" in stylesheet
    assert "state.user.role = roleNames[profile.role] || profile.role" in script

def test_analyst_password_reset_modal_replaces_prompt():
    """El restablecimiento usa un modal accesible, nunca window.prompt()."""
    script = Path("src/securecode/static/js/app.js").read_text(encoding="utf-8")
    html = Path("src/securecode/static/index.html").read_text(encoding="utf-8")
    assert "prompt(" not in script
    assert 'id="passwordResetModal"' in html
    assert 'id="passwordResetStrategyGroup"' in html
    assert 'id="resetStrategyGenerate"' in html
    assert 'id="resetStrategyDefined"' in html
    assert 'name="resetPasswordStrategy"' in html
    assert 'id="passwordResetPasswordFieldGroup"' in html
    assert 'id="passwordResetGenerateNote"' in html
    assert "Generar contraseña segura" in html
    assert "Definir contraseña" in html
    assert "El sistema crea una y la muestra una sola vez" in html
    assert "Se muestra una sola vez. Entrégala por un canal seguro." in html
    assert "function updatePasswordResetVisibility()" in script
    assert "const generateTemp = target.scope === 'organization'" in script
    assert ("const payload = generateTemp\n"
            "        ? { generate_temp: true }\n"
            "        : { password: document.getElementById('resetUserPassword').value };") in script
    assert "openOrganizationPasswordPanel(target.username, tempPassword)" in script
    assert 'id="orgPasswordCopyBtn"' in html


def test_browser_session_frontend_uses_cookies_and_csrf():
    script = Path("src/securecode/static/js/app.js").read_text(encoding="utf-8")
    assert "securecode_token" not in script
    assert "data.access_token" not in script
    assert "headers.delete('Authorization')" in script
    assert "fetch('/api/v1/auth/session'" in script
    assert "state.csrfToken = data.csrf_token;" in script
    assert "headers.set('X-CSRF-Token', state.csrfToken);" in script
    assert "credentials: 'same-origin'" in script
    assert "function readCsrfCookie()" in script
    assert "localStorage.removeItem('securecode_token')" not in script


def test_rules_catalog_endpoint():
    response = client.get("/api/v1/rules")
    assert response.status_code == 200
    data = response.json()
    assert "rules" in data
    assert isinstance(data["rules"], list)
    rule_ids = [r.get("control_id") for r in data["rules"]]
    assert "GH-001" in rule_ids
    assert "GH-002" in rule_ids
    assert "GH-003" in rule_ids
    assert data["active_controls"] == len(data["rules"])
    assert data["catalog_version"] == "1"

def test_system_overview_endpoint():
    response = client.get("/api/v1/system/overview")
    assert response.status_code == 401


def test_console_routes_gh002_to_effective_v3_without_legacy_fallback():
    script = Path("src/securecode/static/js/app.js").read_text(encoding="utf-8")
    execution = script.split("async function executeEvaluation(", 1)[1].split("function renderEvaluationResult(", 1)[0]
    assert ("const endpoint = controlId === 'GH-002'\n"
            "      ? '/api/v2/evaluations/gh-002'\n"
            "      : `/api/v1/evaluations/${controlId.toLowerCase()}`;") in execution
    assert execution.count("authFetch(") == 1
    assert "PR y revisión obligatorios (v3)" in script
    assert "/api/v2/evaluations/gh-002" in client.get("/openapi.json").json()["paths"]


def test_openapi_operation_ids_are_unique():
    paths = client.get("/openapi.json").json()["paths"]
    operations = [
        entry
        for path in paths.values()
        for entry in path.values()
        if isinstance(entry, dict) and "operationId" in entry
    ]
    operation_ids = [entry["operationId"] for entry in operations]
    assert operation_ids
    assert len(operation_ids) == len(set(operation_ids))
