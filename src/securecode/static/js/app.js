/**
 * SecureCode Frontend Client Application
 * Arquitectura modular reactiva en Vanilla JS
 * Inspirado en ChatGPT y Gemini (Dark/Light Mode, Minimalista, Responsive)
 */

(() => {
  'use strict';

  function readCsrfCookie() {
    const prefix = 'securecode_csrf=';
    for (const part of document.cookie.split(';')) {
      const item = part.trim();
      if (item.startsWith(prefix)) return decodeURIComponent(item.slice(prefix.length));
    }
    return null;
  }

  // --- Estado de la Aplicación ---
  const state = {
    csrfToken: readCsrfCookie(),
    user: JSON.parse(localStorage.getItem('securecode_user') || 'null') || {
      username: 'Iniciar sesión',
      role: 'Acceso seguro requerido',
      plan: 'Enterprise Academic',
      usedQuota: 4104,
      maxQuota: 20480, // Basado en el análisis de 500 MB de Supabase en el informe ES2
      slaAvailability: '99.5%'
    },
    accessRole: null,
    activeTab: 'evaluator',
    selectedControl: 'GH-001',
    evaluationAbortController: null,
    branchDiscoveryController: null,
    branchDiscoverySequence: 0,
    passwordResetTarget: null,
    publicRecoveryToken: null,
    adminUsers: [],
    // Nunca exponer evidencia cacheada antes de validar una sesión.
    evalHistory: [],
    finops: null,
    managementReport: null,
    enterpriseTrial: null,
    systemHealth: { status: 'checking', latencyMs: null },
    rules: [
      {
        control_id: 'GH-001',
        name: 'Branch Review Policy',
        description: 'Exige un mínimo de 2 revisiones aprobadas y descarte de revisiones obsoletas en ramas protegidas.',
        short_description: '≥ 2 aprobaciones y descarte de revisiones obsoletas',
        branch_required: true,
        rule_file: 'rules/GH-001.json',
        operators: 'AND(required_review_approvals GTE 2, dismiss_stale_reviews EQ true)'
      },
      {
        control_id: 'GH-002',
        name: 'Default Branch Protection',
        description: 'Exige PR y al menos una revisión en la rama predeterminada, con evidencia completa y sin bypass no acotado observable.',
        short_description: 'PR y revisión obligatorios (v3)',
        branch_required: false,
        rule_file: 'src/securecode/rules/GH-002-V3.json',
        operators: 'PR requerido, revisión requerida y ausencia de bypass no acotado'
      },
      {
        control_id: 'GH-003',
        name: 'Signed Commit Enforcement',
        description: 'Exige que GitHub requiera commits firmados en la rama auditada.',
        short_description: 'Firmas de commits exigidas en la rama auditada',
        branch_required: true,
        rule_file: 'rules/GH-003.json',
        operators: 'required_signatures_enabled EQ true'
      }
    ]
  };

  async function revokeServerSession() {
    try {
      const headers = new Headers();
      if (state.csrfToken) headers.set('X-CSRF-Token', state.csrfToken);
      await fetch('/api/v1/auth/logout', {
        method: 'POST',
        headers,
        credentials: 'same-origin'
      });
    } catch {
      console.warn('No fue posible revocar la sesión en el servidor.');
    }
  }

  async function authFetch(url, options = {}) {
    const headers = new Headers(options.headers || {});
    headers.delete('Authorization');
    const method = (options.method || 'GET').toUpperCase();
    if (state.csrfToken && !['GET', 'HEAD', 'OPTIONS'].includes(method)) {
      headers.set('X-CSRF-Token', state.csrfToken);
    }
    const response = await fetch(url, { ...options, headers, credentials: 'same-origin' });
    if (response.status === 401 && state.csrfToken) {
      clearLocalSession();
    }
    return response;
  }

  // --- Inicialización al Cargar el DOM ---
  document.addEventListener('DOMContentLoaded', () => {
    initThemeManager();
    initNavigation();
    initEvaluator();
    initHistory();
    initDashboard();
    initManagementReport();
    initSubscription();
    initEnterpriseTrial();
    initAdminConsole();
    initOrganizationConsole();
    initClientSettings();
    initAuthModal();
    handleAccountActionLink();
    updateAdminAccess();
    syncAuthenticatedUser();
    checkSystemHealth();
    setInterval(checkSystemHealth, 30000);
  });

  // --- Gestor de Temas (Dark / Light / System) ---
  function initThemeManager() {
    const metaTheme = document.querySelector('meta[name="color-scheme"]');
    const toggleBtn = document.getElementById('btnThemeToggle');
    const currentThemeText = document.getElementById('currentThemeText');

    function applyTheme(theme) {
      if (theme === 'dark' || theme === 'light') {
        metaTheme.content = theme;
        localStorage.setItem('color-scheme', theme);
        currentThemeText.textContent = theme === 'dark' ? 'Oscuro' : 'Claro';
      } else {
        metaTheme.content = 'light dark';
        localStorage.removeItem('color-scheme');
        currentThemeText.textContent = 'Sistema';
      }
    }

    const saved = localStorage.getItem('color-scheme') || 'light dark';
    applyTheme(saved);

    toggleBtn.addEventListener('click', () => {
      const current = metaTheme.content;
      if (current === 'light dark') {
        applyTheme('dark');
      } else if (current === 'dark') {
        applyTheme('light');
      } else {
        applyTheme('light dark');
      }
    });
  }

  function applyPersistedTheme(theme) {
    const metaTheme = document.querySelector('meta[name="color-scheme"]');
    const currentThemeText = document.getElementById('currentThemeText');
    if (!metaTheme) return;
    if (theme === 'dark' || theme === 'light') {
      metaTheme.content = theme;
      localStorage.setItem('color-scheme', theme);
      if (currentThemeText) currentThemeText.textContent = theme === 'dark' ? 'Oscuro' : 'Claro';
    } else {
      metaTheme.content = 'light dark';
      localStorage.removeItem('color-scheme');
      if (currentThemeText) currentThemeText.textContent = 'Sistema';
    }
  }

  // --- Configuración persistida de la cuenta ---
  function initClientSettings() {
    const form = document.getElementById('clientSettingsForm');
    if (form) form.addEventListener('submit', saveClientSettings);
    updateSettingsAccess();
  }

  function updateSettingsAccess() {
    const panel = document.getElementById('clientSettingsPanel');
    const notice = document.getElementById('settingsAccessNotice');
    const authenticated = Boolean(state.csrfToken && state.accessRole);
    if (panel) panel.hidden = !authenticated;
    if (notice) notice.hidden = authenticated;
  }

  async function loadClientSettings() {
    updateSettingsAccess();
    if (!state.csrfToken) return;
    try {
      const res = await authFetch('/api/v1/settings', { headers: {} });
      if (!res.ok) throw new Error('No se pudieron recuperar las preferencias');
      applyClientSettings(await res.json());
    } catch {
      const feedback = document.getElementById('settingsFeedback');
      if (feedback) feedback.textContent = 'No fue posible cargar tus preferencias. Puedes reintentar al guardar.';
    }
  }

  function normalizeOptionalRepository(value) {
    if (typeof value !== 'string') return '';
    const normalized = value.trim();
    return ['undefined', 'null'].includes(normalized.toLowerCase()) ? '' : normalized;
  }

  function applyClientSettings(settings) {
    state.clientSettings = settings;
    const defaultRepository = normalizeOptionalRepository(settings.default_repository);
    document.getElementById('settingsRepository').value = defaultRepository;
    document.getElementById('settingsBranch').value = settings.default_branch || 'main';
    document.getElementById('settingsLocale').value = settings.locale || 'es-CL';
    document.getElementById('settingsTimezone').value = settings.timezone || 'America/Santiago';
    document.getElementById('settingsTheme').value = settings.theme || 'system';
    document.getElementById('notifyEvaluationCompleted').checked = Boolean(settings.notify_evaluation_completed);
    document.getElementById('notifyEvaluationFailure').checked = Boolean(settings.notify_evaluation_failure);
    document.getElementById('notifyWeeklyDigest').checked = Boolean(settings.notify_weekly_digest);
    applyPersistedTheme(settings.theme || 'system');

    const repoInput = document.getElementById('repoInput');
    const branchInput = document.getElementById('branchInput');
    if (repoInput && !repoInput.value && defaultRepository) repoInput.value = defaultRepository;
    if (branchInput && (!branchInput.value || branchInput.value === 'main') && settings.default_branch) branchInput.value = settings.default_branch;
  }

  async function saveClientSettings(event) {
    event.preventDefault();
    const feedback = document.getElementById('settingsFeedback');
    const button = document.getElementById('btnSaveClientSettings');
    const payload = {
      default_repository: document.getElementById('settingsRepository').value.trim(),
      default_branch: document.getElementById('settingsBranch').value.trim(),
      locale: document.getElementById('settingsLocale').value,
      timezone: document.getElementById('settingsTimezone').value,
      theme: document.getElementById('settingsTheme').value,
      notify_evaluation_completed: document.getElementById('notifyEvaluationCompleted').checked,
      notify_evaluation_failure: document.getElementById('notifyEvaluationFailure').checked,
      notify_weekly_digest: document.getElementById('notifyWeeklyDigest').checked
    };
    if (button) button.disabled = true;
    if (feedback) feedback.textContent = 'Guardando preferencias…';
    try {
      const res = await authFetch('/api/v1/settings', {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
      if (!res.ok) throw new Error(await getApiError(res, 'No se pudieron guardar las preferencias.'));
      applyClientSettings(await res.json());
      if (feedback) feedback.textContent = 'Preferencias guardadas correctamente.';
    } catch (error) {
      if (feedback) feedback.textContent = error.message;
    } finally {
      if (button) button.disabled = false;
    }
  }

  // --- Navegación entre Vistas ---
  function initNavigation() {
    const navItems = document.querySelectorAll('.nav-item[data-view]');
    const btnNewEval = document.getElementById('btnNewEval');
    const btnToggleSidebar = document.getElementById('btnToggleSidebar');
    const sidebar = document.getElementById('sidebar');

    navItems.forEach(item => {
      item.addEventListener('click', () => {
        if (item.dataset.view === 'admin' && !isPlatformAdmin()) return;
        if (item.dataset.view === 'admin') {
          const menu = document.getElementById('adminSubmenu');
          if (menu) {
            menu.hidden = !menu.hidden;
            item.setAttribute('aria-expanded', String(!menu.hidden));
          }
          return;
        }
        if (item.dataset.view === 'organization' && !['organization_owner','organization_admin'].includes(state.accessRole)) return;
        if (item.dataset.view === 'management-report' && !isOrganizationOwner()) return;
        switchView(item.dataset.view, item.dataset.title);
      });
    });

    if (btnNewEval) {
      btnNewEval.addEventListener('click', () => {
        switchView('evaluator', 'Evaluador de Controles');
        document.getElementById('repoInput')?.focus();
      });
    }

    if (btnToggleSidebar && sidebar) {
      btnToggleSidebar.addEventListener('click', () => {
        sidebar.classList.toggle('mobile-open');
      });
    }

    updateAdminAccess();
  }

  function isPlatformAdmin() {
    return Boolean(state.csrfToken && state.accessRole === 'platform_admin');
  }

  function isOrganizationOwner() {
    return Boolean(state.csrfToken && state.accessRole === 'organization_owner');
  }

  function switchView(viewId, title) {
    if ((viewId === 'admin' && !isPlatformAdmin()) ||
      (viewId === 'organization' && !['organization_owner','organization_admin'].includes(state.accessRole)) ||
      (viewId === 'management-report' && !isOrganizationOwner())) {
      viewId = 'evaluator';
      title = 'Evaluador de Controles';
    }

    state.activeTab = viewId;
    document.querySelectorAll('.nav-item[data-view]').forEach(item => {
      item.classList.toggle('active', item.dataset.view === viewId);
    });
    document.querySelectorAll('.view-panel').forEach(panel => {
      panel.classList.toggle('active', panel.id === `view-${viewId}`);
    });

    const pageTitle = document.getElementById('pageTitleText');
    if (title && pageTitle) pageTitle.textContent = title;
    if (viewId === 'management-report') loadManagementReport();
    if (window.innerWidth <= 768) document.getElementById('sidebar')?.classList.remove('mobile-open');
  }

  function updateAdminAccess() {
    const adminNav = document.querySelector('.nav-item[data-view="admin"]');
    const organizationNav = document.querySelector('.nav-item[data-view="organization"]');
    const managementReportNav = document.querySelector('.nav-item[data-view="management-report"]');
    const finopsNav = document.querySelector('.nav-item[data-view="usage"]');
    const subscriptionNav = document.querySelector('.nav-item[data-view="subscription"]');
    const settingsNav = document.querySelector('.nav-item[data-view="settings"]');
    const allowed = isPlatformAdmin();
    const adminSubmenu = document.getElementById('adminSubmenu');
    if (adminSubmenu && !allowed) adminSubmenu.hidden = true;
    if (adminNav && !allowed) adminNav.setAttribute('aria-expanded', 'false');
    if (adminNav) {
      adminNav.hidden = !allowed;
      adminNav.setAttribute('aria-hidden', String(!allowed));
    }
    const ownerAllowed = isOrganizationOwner();
    const managerAllowed = Boolean(state.csrfToken && ['organization_owner','organization_admin'].includes(state.accessRole));
    const viewerOnly = state.accessRole === 'viewer';
    const evaluatorNav = document.querySelector('.nav-item[data-view="evaluator"]');
    const hideEvaluator = ownerAllowed || allowed;
    if (evaluatorNav) {
      evaluatorNav.hidden = hideEvaluator;
      evaluatorNav.setAttribute('aria-hidden', String(hideEvaluator));
    }
    const evalFormCard = document.getElementById('evaluatorForm')?.closest('.eval-card');
    if (evalFormCard) evalFormCard.hidden = viewerOnly || hideEvaluator;
    const newEval = document.getElementById('btnNewEval');
    if (newEval) newEval.hidden = viewerOnly || hideEvaluator;
    const resetResult = document.getElementById('btnResetResult');
    if (resetResult) resetResult.hidden = viewerOnly || hideEvaluator;
    const budgetControlCard = document.getElementById('finopsBudgetControlCard');
    if (budgetControlCard) budgetControlCard.hidden = !allowed;
    const historyTitle = document.getElementById('btnExportHistory')?.closest('.sidebar-section-title');
    if (historyTitle) historyTitle.hidden = hideEvaluator;
    const historyFilter = document.getElementById('historyFilter');
    if (historyFilter && hideEvaluator) historyFilter.hidden = true;
    const historyList = document.getElementById('historyList');
    if (historyList) historyList.hidden = hideEvaluator;
    if (hideEvaluator && document.getElementById('view-evaluator')?.classList.contains('active')) {
      if (allowed) {
        switchView('admin', 'Consola de Administración');
      } else {
        switchView('management-report', 'Informe de Gestión');
      }
    }
    if (organizationNav) {
      organizationNav.hidden = !managerAllowed;
      organizationNav.setAttribute('aria-hidden', String(!managerAllowed));
    }
    if (managementReportNav) {
      managementReportNav.hidden = !ownerAllowed;
      managementReportNav.setAttribute('aria-hidden', String(!ownerAllowed));
    }
    if (finopsNav) {
      finopsNav.hidden = !ownerAllowed;
      finopsNav.setAttribute('aria-hidden', String(!ownerAllowed));
    }
    if (subscriptionNav) {
      subscriptionNav.hidden = !ownerAllowed;
      subscriptionNav.setAttribute('aria-hidden', String(!ownerAllowed));
    }
    const authenticated = Boolean(state.csrfToken && state.accessRole);
    if (settingsNav) {
      settingsNav.hidden = !authenticated || viewerOnly;
      settingsNav.setAttribute('aria-hidden', String(!authenticated || viewerOnly));
    }
    if (!allowed && state.activeTab === 'admin') switchView('evaluator', 'Evaluador de Controles');
    if (!managerAllowed && state.activeTab === 'organization') switchView('evaluator', 'Evaluador de Controles');
    if (!ownerAllowed && state.activeTab === 'management-report') switchView('evaluator', 'Evaluador de Controles');
  }

  // --- Comprobación de Salud de la API (/health) ---
  async function checkSystemHealth() {
    const indicator = document.getElementById('systemStatusText');
    const pulseDot = document.getElementById('pulseDot');
    const startTime = performance.now();

    try {
      const res = await fetch('/health');
      const latency = Math.round(performance.now() - startTime);
      state.systemHealth.latencyMs = latency;

      if (res.ok) {
        state.systemHealth.status = 'online';
        if (indicator) indicator.textContent = `API Operativa (${latency} ms)`;
        if (pulseDot) pulseDot.style.backgroundColor = 'var(--color-pass)';
      } else {
        state.systemHealth.status = 'degraded';
        if (indicator) indicator.textContent = 'API Degradada';
        if (pulseDot) pulseDot.style.backgroundColor = 'var(--color-unknown)';
      }
    } catch {
      state.systemHealth.status = 'offline';
      if (indicator) indicator.textContent = 'Sin Conexión';
      if (pulseDot) pulseDot.style.backgroundColor = 'var(--color-fail)';
    }

    updateAdminHealthCard();
  }

  // --- Lógica del Evaluador de Controles (Core) ---
  function initEvaluator() {
    const form = document.getElementById('evaluatorForm');
    const repoInput = document.getElementById('repoInput');
    const branchInput = document.getElementById('branchInput');
    const chips = document.querySelectorAll('.chip-btn[data-repo]');
    const btnSubmit = document.getElementById('btnSubmitEval');
    const btnCancel = document.getElementById('btnCancelEval');
    if (!form) return;

    // Never expose a technical fallback value in a form field. This also
    // recovers safely from older local browser state that stored "undefined".
    if (repoInput && ['undefined', 'null'].includes(repoInput.value.trim().toLowerCase())) {
      repoInput.value = '';
    }

    renderControlSelector();
    loadControlCatalog();
    updateEvaluatorProgress();

    let branchDiscoveryTimer = null;
    repoInput?.addEventListener('input', () => {
      updateEvaluatorProgress();
      state.branchDiscoverySequence++;
      state.branchDiscoveryController?.abort();
      document.getElementById('branchOptions').innerHTML = '';
      clearTimeout(branchDiscoveryTimer);
      branchDiscoveryTimer = setTimeout(loadRepositoryBranches, 350);
    });
    const branchSelect = document.getElementById('branchSelect');
    branchSelect?.addEventListener('change', () => {
      if (branchSelect.value === '__custom__') {
        branchSelect.hidden = true;
        if (branchInput) {
          branchInput.hidden = false;
          branchInput.value = '';
          branchInput.focus();
        }
      } else if (branchInput) {
        branchInput.value = branchSelect.value;
      }
      updateEvaluatorProgress();
    });
    branchInput?.addEventListener('input', updateEvaluatorProgress);

    // Chips de ejemplo rápido
    chips.forEach(chip => {
      chip.addEventListener('click', () => {
        const repoVal = chip.dataset.repo;
        const branchVal = chip.dataset.branch || 'main';
        if (repoInput) repoInput.value = repoVal;
        if (branchInput) branchInput.value = branchVal;
        loadRepositoryBranches();
        updateEvaluatorProgress();
      });
    });

    // Un visitante debe poder solicitar autenticación incluso si aún no ha
    // completado los campos required del formulario.
    btnSubmit?.addEventListener('click', (event) => {
      if (state.csrfToken) return;
      event.preventDefault();
      setEvaluatorFeedback('Inicia sesión para ejecutar una evaluación y guardar su evidencia.', 'neutral');
      openAuthModal();
    });

    // Envío del formulario
    form.addEventListener('submit', async (e) => {
      e.preventDefault();

      // La interfaz debe detener al visitante antes de solicitar una
      // evaluación. El servidor conserva su propio 401 como defensa final.
      if (!state.csrfToken) {
        setEvaluatorFeedback('Inicia sesión para ejecutar una evaluación y guardar su evidencia.', 'neutral');
        openAuthModal();
        return;
      }

      const rawRepo = repoInput.value.trim();
      const branch = branchInput ? branchInput.value.trim() : 'main';

      const normalizedRepository = normalizeGithubRepository(rawRepo);
      if (!normalizedRepository) {
        setEvaluatorFeedback('Ingresa un repositorio válido con formato owner/repo o una URL completa de GitHub.', 'error');
        repoInput.focus();
        return;
      }

      const { owner, repository, canonical } = normalizedRepository;
      repoInput.value = canonical;

      const selectedRule = getSelectedRule();
      if (selectedRule?.branch_required && !branch) {
        setEvaluatorFeedback('Indica la rama que deseas auditar para este control.', 'error');
        branchInput?.focus();
        return;
      }

      state.evaluationAbortController = new AbortController();
      setEvaluationBusy(true);

      try {
        await executeEvaluation(state.selectedControl, owner, repository, branch, state.evaluationAbortController.signal);
        setEvaluatorFeedback('Evaluación finalizada. La evidencia se guardó de forma inmutable.', 'success');
      } catch (err) {
        if (err.name === 'AbortError') {
          setEvaluatorFeedback('La evaluación fue cancelada antes de finalizar. No se registró ningún resultado.', 'neutral');
        } else {
          renderErrorResult(err.message);
        }
      } finally {
        state.evaluationAbortController = null;
        setEvaluationBusy(false);
      }
    });

    btnCancel?.addEventListener('click', () => state.evaluationAbortController?.abort());

    // Botón de copia de Hash
    const btnCopyHash = document.getElementById('btnCopyHash');
    if (btnCopyHash) {
      btnCopyHash.addEventListener('click', () => {
        const hashText = document.getElementById('resultHashText').textContent;
        navigator.clipboard.writeText(hashText).then(() => {
          btnCopyHash.textContent = '¡Copiado!';
          setTimeout(() => { btnCopyHash.innerHTML = '<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg> Copiar'; }, 2000);
        });
      });
    }

    document.getElementById('btnCopyVerificationLink')?.addEventListener('click', () => {
      const evaluationId = document.getElementById('resEvaluationId')?.textContent;
      if (!evaluationId || evaluationId === 'Sin persistencia') return;
      const verifyUrl = `${window.location.origin}/api/v1/verify/${encodeURIComponent(evaluationId)}`;
      navigator.clipboard.writeText(verifyUrl).then(() => {
        const button = document.getElementById('btnCopyVerificationLink');
        button.textContent = 'Enlace copiado';
        setTimeout(() => { button.textContent = 'Verificar'; }, 2000);
      });
    });

    // Botón de nueva evaluación desde tarjeta de resultados
    const btnResetResult = document.getElementById('btnResetResult');
    if (btnResetResult) {
      btnResetResult.addEventListener('click', () => {
        document.getElementById('resultContainer').classList.remove('active');
        window.scrollTo({ top: 0, behavior: 'smooth' });
      });
    }
  }

  async function loadRepositoryBranches() {
    const repoInput = document.getElementById('repoInput');
    const branchSelect = document.getElementById('branchSelect');
    const branchInput = document.getElementById('branchInput');
    const options = document.getElementById('branchOptions');
    const help = document.getElementById('branchInputHelp');
    const normalized = normalizeGithubRepository(repoInput?.value || '');
    if (!normalized || !state.csrfToken || !options) return;
    state.branchDiscoveryController?.abort();
    const controller = new AbortController();
    state.branchDiscoveryController = controller;
    const sequence = ++state.branchDiscoverySequence;
    if (help) help.textContent = 'Consultando ramas visibles en GitHub…';
    try {
      const res = await authFetch(`/api/v1/github/repositories/${encodeURIComponent(normalized.owner)}/${encodeURIComponent(normalized.repository)}/branches`, { headers: {}, signal: controller.signal });
      if (!res.ok) throw new Error('No se pudieron cargar las ramas disponibles.');
      const data = await res.json();
      if (sequence !== state.branchDiscoverySequence) return; // a newer repo value won the race
      const branches = Array.isArray(data.branches) ? data.branches : [];
      options.innerHTML = branches.map(branch => `<option value="${escapeHTML(branch)}"></option>`).join('');
      if (branchInput && (!branchInput.value || branchInput.value === 'main') && data.default_branch) branchInput.value = data.default_branch;
      if (branchSelect && branches.length > 0) {
        const currentBranch = branchInput?.value.trim() || data.default_branch || branches[0];
        if (!branches.includes(currentBranch)) branches.unshift(currentBranch);
        branchSelect.innerHTML = branches.map(branch => `<option value="${escapeHTML(branch)}">${escapeHTML(branch)}</option>`).join('') + '<option value="__custom__">Escribir otra rama…</option>';
        branchSelect.value = currentBranch;
        branchSelect.hidden = false;
        if (branchInput) branchInput.hidden = true;
      } else if (branchSelect) {
        branchSelect.hidden = true;
        if (branchInput) branchInput.hidden = false;
      }
      if (help) help.textContent = `Rama predeterminada: ${data.default_branch}. Selecciona una rama de la lista (${branches.length} disponibles).`;
      updateEvaluatorProgress();
    } catch (error) {
      if (error.name === 'AbortError') return;
      if (sequence === state.branchDiscoverySequence) {
        if (branchSelect) branchSelect.hidden = true;
        if (branchInput) branchInput.hidden = false;
        if (help) help.textContent = 'No fue posible cargar ramas; puedes escribir una rama manualmente.';
      }
    }
  }

  function getSelectedRule() {
    return state.rules.find(rule => rule.control_id === state.selectedControl) || state.rules[0];
  }

  function renderControlSelector() {
    const selector = document.getElementById('controlSelector');
    if (!selector) return;
    selector.innerHTML = state.rules.map(rule => `
      <button type="button" class="control-btn ${rule.control_id === state.selectedControl ? 'active' : ''}" data-control="${escapeHTML(rule.control_id)}" role="radio" aria-checked="${rule.control_id === state.selectedControl}">
        <span class="control-code">Control Canónico ${escapeHTML(rule.control_id)}</span>
        <span>${escapeHTML(rule.name)}</span>
        <span class="control-description">${escapeHTML(rule.short_description || rule.description)}</span>
      </button>`).join('');
    selector.querySelectorAll('.control-btn').forEach(button => {
      button.addEventListener('click', () => selectControl(button.dataset.control));
    });
    selectControl(state.selectedControl, false);
  }

  function selectControl(controlId, focus = true) {
    const rule = state.rules.find(item => item.control_id === controlId) || state.rules[0];
    if (!rule) return;
    state.selectedControl = rule.control_id;
    document.querySelectorAll('.control-btn').forEach(button => {
      const active = button.dataset.control === rule.control_id;
      button.classList.toggle('active', active);
      button.setAttribute('aria-checked', String(active));
      if (active && focus) button.focus();
    });
    const branchGroup = document.getElementById('branchInputGroup');
    const branchInput = document.getElementById('branchInput');
    if (branchGroup) branchGroup.hidden = !rule.branch_required;
    if (branchInput) branchInput.required = Boolean(rule.branch_required);
    const help = document.getElementById('evaluatorControlHelp');
    if (help) help.textContent = rule.description;
    updateEvaluatorProgress();
  }

  function updateEvaluatorProgress() {
    const selectedRule = getSelectedRule();
    const repositoryInput = document.getElementById('repoInput');
    const branchInput = document.getElementById('branchInput');
    const progress = document.getElementById('evaluationProgress');
    const repositoryReady = Boolean(normalizeGithubRepository(repositoryInput?.value || ''));
    const branchReady = !selectedRule?.branch_required || Boolean(branchInput?.value.trim());
    const readyToEvaluate = repositoryReady && branchReady;

    document.querySelectorAll('[data-evaluation-step]').forEach(step => {
      const name = step.dataset.evaluationStep;
      const completed = name === 'control' || (name === 'repository' && repositoryReady);
      const current = (name === 'repository' && !repositoryReady) || (name === 'review' && readyToEvaluate);
      step.classList.toggle('is-complete', completed);
      step.classList.toggle('is-current', current);
    });

    if (!progress) return;
    if (!repositoryReady) {
      progress.textContent = 'Paso 2 de 3 · Indica un repositorio de GitHub válido.';
    } else if (!branchReady) {
      progress.textContent = 'Paso 2 de 3 · Indica la rama que deseas revisar.';
    } else {
      progress.textContent = 'Paso 3 de 3 · Todo listo para evaluar y revisar la evidencia.';
    }
  }

  async function loadControlCatalog() {
    try {
      const res = await fetch('/api/v1/rules', { headers: { Accept: 'application/json' } });
      if (!res.ok) throw new Error('No disponible');
      const catalog = await res.json();
      const deployedIds = new Set((catalog.rules || []).map(rule => rule.control_id || rule.id));
      const deployedRules = state.rules.filter(rule => deployedIds.has(rule.control_id));
      if (deployedRules.length) state.rules = deployedRules;
      const count = Number.isInteger(catalog.active_controls) ? catalog.active_controls : state.rules.length;
      const countElement = document.getElementById('activeControlsCount');
      if (countElement) countElement.textContent = String(count).padStart(2, '0');
      renderControlSelector();
    } catch {
      // The preloaded catalog remains usable if the public catalog endpoint is temporarily unavailable.
      setEvaluatorFeedback('Catálogo local disponible; no fue posible confirmar la versión desplegada.', 'neutral');
    }
  }

  function setEvaluatorFeedback(message = '', tone = 'neutral') {
    const feedback = document.getElementById('evaluatorFeedback');
    if (!feedback) return;
    feedback.textContent = message;
    feedback.dataset.tone = tone;
  }

  function setEvaluationBusy(isBusy) {
    const button = document.getElementById('btnSubmitEval');
    const cancel = document.getElementById('btnCancelEval');
    const form = document.getElementById('evaluatorForm');
    if (button) {
      button.disabled = isBusy;
      button.innerHTML = isBusy ? `
        <svg class="animate-spin" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10" stroke-opacity="0.25"></circle><path d="M12 2a10 10 0 0 1 10 10"></path></svg>
        <span>Evaluando evidencia...</span>` : `
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polygon points="5 3 19 12 5 21 5 3"></polygon></svg>
        <span>Evaluar repositorio</span>`;
    }
    if (cancel) cancel.hidden = !isBusy;
    if (form) form.setAttribute('aria-busy', String(isBusy));
    if (isBusy) setEvaluatorFeedback('Consultando evidencia de GitHub. Puedes cancelar mientras la solicitud sigue en curso.', 'neutral');
  }

  function normalizeGithubRepository(input) {
    const value = String(input || '').trim().replace(/\/$/, '').replace(/\.git$/i, '');
    if (!value) return null;

    let path = value;
    if (/^https?:\/\//i.test(value)) {
      let parsed;
      try {
        parsed = new URL(value);
      } catch {
        return null;
      }
      if (parsed.protocol !== 'https:' || parsed.hostname.toLowerCase() !== 'github.com') return null;
      path = parsed.pathname.replace(/^\/+|\/+$/g, '');
    } else if (/^github\.com\//i.test(value)) {
      path = value.replace(/^github\.com\//i, '');
    }

    const parts = path.split('/').filter(Boolean);
    if (parts.length !== 2) return null;
    const [owner, repository] = parts;
    const githubName = /^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$/;
    if (!githubName.test(owner) || !githubName.test(repository)) return null;
    return { owner, repository, canonical: `${owner}/${repository}` };
  }

  // --- Ejecución de la Petición al Backend ---
  async function executeEvaluation(controlId, owner, repo, branch, signal) {
    const needsBranch = getSelectedRule()?.branch_required === true;
    // GH-002 v3 evaluates effective review protection, not the legacy flag.
    const endpoint = controlId === 'GH-002'
      ? '/api/v2/evaluations/gh-002'
      : `/api/v1/evaluations/${controlId.toLowerCase()}`;
    const payload = needsBranch
      ? { owner, repository: repo, branch: branch || 'main' }
      : { owner, repository: repo };

    const headers = {
      'Content-Type': 'application/json',
      'Accept': 'application/json'
    };

    if (state.csrfToken) {
      if (state.enterpriseTrial?.status === 'active') {
        headers['Idempotency-Key'] = typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
          ? crypto.randomUUID()
          : 'trial-' + Date.now() + '-' + Math.random().toString(36).slice(2);
      }
    }

    const res = await authFetch(endpoint, {
      method: 'POST',
      headers,
      body: JSON.stringify(payload),
      signal
    });

    if (res.status === 401) {
      openAuthModal();
      throw new Error('401 No autorizado: inicie sesión con credenciales válidas.');
    }

    if (res.status === 502) {
      renderServiceUnavailable('Falla de infraestructura o comunicación ascendente con la API de GitHub (HTTP 502). No se registró evaluación parcial.');
      throw new Error('No fue posible consultar GitHub. Reintenta en unos minutos.');
    }

    if (res.status === 422) {
      throw new Error(await getApiError(res, 'Los datos del repositorio o la rama no cumplen el formato válido de GitHub.'));
    }

    if (res.status === 400 || res.status === 403 || res.status === 409) {
      throw new Error(await getApiError(res, 'La evaluación fue rechazada por un control de acceso o cuota.'));
    }

    if (!res.ok) {
      throw new Error(`Error en el servidor: HTTP ${res.status}`);
    }

    const data = await res.json();
    renderEvaluationResult(data);
    addHistoryEntry(data);
    incrementUsedQuota();
  }

  // --- Renderizado del Resultado Triestado (PASS / FAIL / UNKNOWN) ---
  function renderEvaluationResult(data) {
    const container = document.getElementById('resultContainer');
    const banner = document.getElementById('resultBanner');
    const bannerIcon = document.getElementById('resultBannerIcon');
    const bannerTitle = document.getElementById('resultBannerTitle');
    const bannerBadge = document.getElementById('resultBannerBadge');
    const explanation = data.explanation || {};
    const reason = explanation.summary?.reason;
    const status = data.status;

    banner.className = `result-banner ${status.toLowerCase()}`;

    if (status === 'PASS') {
      bannerIcon.textContent = '✓';
      bannerTitle.textContent = 'PASS — Control Conforme';
      bannerBadge.textContent = 'CONFORME';
      renderAction(reason || 'La configuración actual satisface todos los criterios de la regla canónica.');
    } else if (status === 'FAIL') {
      bannerIcon.textContent = '✗';
      bannerTitle.textContent = 'FAIL — Control No Conforme';
      bannerBadge.textContent = 'NO CONFORME';
      renderAction(reason || 'Ajuste la configuración de protección en el repositorio de GitHub y vuelva a evaluar.');
    } else {
      bannerIcon.textContent = '?';
      bannerTitle.textContent = 'UNKNOWN — Evidencia Insuficiente';
      bannerBadge.textContent = 'DESCONOCIDO';
      renderAction(reason || 'La evidencia técnica no está disponible o es ambigua. No interpretarlo como incumplimiento.');
    }

    document.getElementById('resControlId').textContent = data.control_id;
    document.getElementById('resRuleVersion').textContent = data.rule
      ? `${data.rule.id} · v${data.rule.version}`
      : 'Regla no informada';
    document.getElementById('resRepository').textContent = `${data.source.repository} (${data.source.branch})`;
    document.getElementById('resEvaluatedAt').textContent = new Date(data.evaluated_at).toLocaleString();
    document.getElementById('resEvaluationId').textContent = data.evaluation_id;
    document.getElementById('resultHashText').textContent = data.evidence.hash;
    renderVerificationBreakdown(data);
    renderExplanation(data);

    const pdfButton = document.getElementById('btnDownloadEvaluationPdf');
    if (pdfButton) {
      pdfButton.hidden = !state.csrfToken || !data.evaluation_id;
      pdfButton.disabled = false;
      pdfButton.textContent = 'Descargar informe PDF';
      pdfButton.dataset.evaluationId = data.evaluation_id || '';
    }

    document.getElementById('jsonPayloadBody').textContent = JSON.stringify(data, null, 2);
    const jsonButton = document.getElementById('btnDownloadEvaluationJson');
    jsonButton.hidden = !state.csrfToken || !data.evaluation_id;
    jsonButton.dataset.evaluationId = data.evaluation_id || '';

    container.classList.add('active');
    container.focus({ preventScroll: true });
    container.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }

  function renderAction(text) {
    const actionEl = document.getElementById('resultActionText');
    if (actionEl) actionEl.textContent = text;
  }

  function renderVerificationBreakdown(data) {
    const summary = document.getElementById('verificationSummary');
    const checks = document.getElementById('verificationChecks');
    const source = document.getElementById('verificationSource');
    if (!summary || !checks || !source) return;

    const resultLabel = data.status === 'PASS' ? 'Cumple' : data.status === 'FAIL' ? 'No cumple' : 'No verificable';
    const checkRow = (label, expected, observed, passed, explanation) => `
      <div class="verification-check ${passed === true ? 'pass' : passed === false ? 'fail' : 'unknown'}">
        <span class="verification-check-icon">${passed === true ? '✓' : passed === false ? '!' : '?'}</span>
        <div>
          <span class="verification-check-label">${escapeHTML(label)}</span>
          <span class="verification-check-outcome">${passed === true ? 'Cumple' : passed === false ? 'No cumple' : 'No se pudo determinar'}</span>
          <span class="verification-check-detail"><b>Se esperaba:</b> ${escapeHTML(expected)}<br><b>Se encontró:</b> ${escapeHTML(observed)}</span>
          <span class="verification-check-reason">${escapeHTML(explanation || '')}</span>
        </div>
      </div>`;

    source.textContent = `Fuente: ${data.source?.type || 'GitHub'} · evidencia consultada ${new Date(data.collected_at).toLocaleString()}`;

    const explanation = data.explanation || {};
    const conditions = Array.isArray(explanation.conditions) ? explanation.conditions : [];
    const historicalNote = explanation.rule?.definition_source === 'current_catalog'
      ? ' Las condiciones siguientes usan el catálogo actual como referencia; no prueban la regla histórica.' : '';
    summary.textContent = `${resultLabel}: comparación de la regla con los valores observados.${historicalNote}`;
    checks.innerHTML = conditions.length ? conditions.map(condition => checkRow(
      condition.label || condition.field || 'Condición',
      condition.expected_display || formatExplanationValue(condition.expected),
      condition.observed_display || formatExplanationValue(condition.observed),
      condition.status === 'PASS' ? true : condition.status === 'FAIL' ? false : null,
      condition.explanation
    )).join('') : '<p class="explanation-empty">No se pudieron reconstruir las condiciones de la regla.</p>';
  }

  function formatExplanationValue(value) {
    if (value === null || value === undefined || value === '') return 'No disponible';
    if (typeof value === 'boolean') return value ? 'Sí' : 'No';
    if (typeof value === 'object') return JSON.stringify(value);
    return String(value);
  }

  function renderExplanation(data) {
    const panel = document.getElementById('explanationPanel');
    if (!panel) return;
    const explanation = data.explanation;
    if (!explanation) {
      panel.hidden = true;
      return;
    }
    panel.hidden = false;

    const summary = explanation.summary || {};
    const assessment = explanation.assessment || {};
    const counts = assessment.condition_counts || {};
    document.getElementById('explanationContext').textContent = `${data.control_id} · ${data.source?.repository || 'Repositorio no disponible'} · Rama: ${data.source?.branch || 'No disponible'}`;
    document.getElementById('explanationScope').textContent = assessment.scope || 'No disponible';
    document.getElementById('explanationEvidenceDescription').textContent = assessment.evidence_description || 'No disponible';
    document.getElementById('explanationLimitations').textContent = assessment.limitations || 'No disponible';
    const total = counts.total ?? 0;
    document.getElementById('explanationCounts').textContent = `${total} ${total === 1 ? 'condición' : 'condiciones'}: ${counts.PASS ?? 0} cumplen, ${counts.FAIL ?? 0} no cumplen, ${counts.UNKNOWN ?? 0} sin determinar`;
    const unknownDetail = document.getElementById('explanationUnknownDetail');
    unknownDetail.textContent = assessment.unknown_detail || '';
    unknownDetail.hidden = !assessment.unknown_detail;
    const reconstruction = explanation.reconstruction || {};
    const warnings = Array.isArray(reconstruction.warnings) ? reconstruction.warnings : [];
    const explanationText = [summary.note, ...warnings].filter(Boolean).join(' ');
    const statusElement = document.getElementById('explanationStatus');
    statusElement.textContent = summary.status || data.status || 'UNKNOWN';
    statusElement.dataset.status = String(summary.status || data.status || 'UNKNOWN').toLowerCase();
    document.getElementById('explanationSummary').textContent = explanationText || 'No se pudo construir la explicación del dictamen.';

    const rule = explanation.rule || {};
    document.getElementById('explanationRuleLabel').textContent = rule.historical_snapshot ? 'Regla aplicada a esta evaluación' : 'Regla del catálogo actual (referencia)';
    document.getElementById('explanationRuleExpression').textContent = rule.expression || 'No informada';

    const traceability = explanation.normative_traceability || {};
    const controls = Array.isArray(traceability.controls) ? traceability.controls : [];
    document.getElementById('explanationNist').textContent = controls.length
      ? controls.map(control => `${control.id} (${control.relationship})`).join(', ')
      : 'No disponible';

    const evidence = explanation.evidence || {};
    const integrityText = evidence.integrity_valid === true
      ? 'Huella verificada'
      : evidence.integrity_valid === false
        ? 'Huella no coincide con el registro'
        : 'No disponible';
    document.getElementById('explanationIntegrity').textContent = integrityText;

    const recommendations = Array.isArray(explanation.recommendations) ? explanation.recommendations : [];
    document.getElementById('explanationRecommendations').innerHTML = recommendations.length
      ? recommendations.map(item => `<li>${escapeHTML(item)}</li>`).join('')
      : '<li>No hay recomendaciones adicionales.</li>';
    document.getElementById('explanationDisclaimer').textContent = traceability.disclaimer || '';
  }

  async function downloadEvaluationPdf() {
    const button = document.getElementById('btnDownloadEvaluationPdf');
    const evaluationId = button?.dataset.evaluationId;
    if (!state.csrfToken || !evaluationId) {
      openAuthModal();
      return;
    }
    button.disabled = true;
    button.textContent = 'Generando PDF…';
    try {
      const res = await authFetch(`/api/v1/evaluations/${encodeURIComponent(evaluationId)}/report.pdf`, {
        headers: {}
      });
      if (res.status === 401) {
        openAuthModal();
        throw new Error('La sesión expiró; inicie sesión nuevamente.');
      }
      if (!res.ok) {
        throw new Error(await getApiError(res, 'No fue posible generar el informe PDF.'));
      }
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = `securecode-${evaluationId}.pdf`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
    } catch (error) {
      setEvaluatorFeedback(`Descarga PDF: ${error.message}`, 'error');
    } finally {
      button.disabled = false;
      button.textContent = 'Descargar informe PDF';
    }
  }

  function downloadEvaluationJson() {
    const button = document.getElementById('btnDownloadEvaluationJson');
    if (!state.csrfToken || !button?.dataset.evaluationId) return;
    const contents = document.getElementById('jsonPayloadBody').textContent;
    const url = URL.createObjectURL(new Blob([contents], { type: 'application/json;charset=utf-8' }));
    const link = document.createElement('a');
    link.href = url;
    link.download = `securecode-evaluacion-${button.dataset.evaluationId.replace(/[^a-zA-Z0-9-]/g, '')}.json`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function renderServiceUnavailable(message) {
    const container = document.getElementById('resultContainer');
    const banner = document.getElementById('resultBanner');
    const bannerIcon = document.getElementById('resultBannerIcon');
    const bannerTitle = document.getElementById('resultBannerTitle');
    const bannerBadge = document.getElementById('resultBannerBadge');

    banner.className = 'result-banner error';
    bannerIcon.textContent = '!';
    bannerTitle.textContent = '502 — Servicio No Disponible';
    bannerBadge.textContent = 'ERROR INFRAESTRUCTURA';
    renderAction(message);

    document.getElementById('resControlId').textContent = 'N/A';
    document.getElementById('resRepository').textContent = 'Falla de conexión aguas arriba';
    document.getElementById('resEvaluatedAt').textContent = new Date().toLocaleString();
    document.getElementById('resEvaluationId').textContent = 'Sin persistencia';
    document.getElementById('resultHashText').textContent = '0000000000000000000000000000000000000000000000000000000000000000';
    document.getElementById('jsonPayloadBody').textContent = JSON.stringify({ error: message, code: 502 }, null, 2);
    document.getElementById('explanationPanel')?.setAttribute('hidden', '');
    const pdfButton = document.getElementById('btnDownloadEvaluationPdf');
    if (pdfButton) pdfButton.hidden = true;
    document.getElementById('btnDownloadEvaluationJson').hidden = true;

    container.classList.add('active');
    container.scrollIntoView({ behavior: 'smooth' });
  }

  function renderErrorResult(msg) {
    setEvaluatorFeedback(`No se pudo procesar la evaluación: ${msg}`, 'error');
  }

  // --- Historial Local de Evaluaciones (Estilo Chat sidebar) ---
  function initHistory() {
    localStorage.removeItem('securecode_history');
    updateHistoryAccess();
    document.getElementById('btnExportHistory')?.addEventListener('click', exportHistoryCSV);
    document.getElementById('historyFilter')?.addEventListener('submit', event => { event.preventDefault(); loadPersistentHistory(); });
    document.getElementById('historyClear')?.addEventListener('click', () => {
      document.getElementById('historyStart').value = '';
      document.getElementById('historyEnd').value = '';
      loadPersistentHistory();
    });
    document.getElementById('btnDownloadEvaluationPdf')?.addEventListener('click', downloadEvaluationPdf);
    document.getElementById('btnDownloadEvaluationJson')?.addEventListener('click', downloadEvaluationJson);
  }

  function addHistoryEntry(data) {
    if (!state.csrfToken || !state.accessRole) return;
    const entry = {
      id: data.evaluation_id,
      control: data.control_id,
      repo: `${data.source.repository}@${data.source.branch}`,
      status: data.status.toLowerCase(),
      time: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
      data: data
    };
    state.evalHistory.unshift(entry);
    if (state.evalHistory.length > 20) state.evalHistory.pop();
    renderHistoryList();
    loadPersistentHistory();
  }

  async function loadPersistentHistory() {
    if (!state.csrfToken || !state.accessRole) {
      state.evalHistory = [];
      updateHistoryAccess();
      return;
    }
    const start = document.getElementById('historyStart')?.value || '';
    const end = document.getElementById('historyEnd')?.value || '';
    const status = document.getElementById('historyFilterStatus');
    if (start && end && start > end) { if (status) status.textContent = 'La fecha inicial debe ser anterior a la final.'; return; }
    const params = new URLSearchParams({ limit: '100' });
    if (start) params.set('start', new Date(`${start}T00:00:00`).toISOString());
    if (end) { const nextDay = new Date(`${end}T00:00:00`); nextDay.setDate(nextDay.getDate() + 1); params.set('end', nextDay.toISOString()); }
    const sequence = state.historyRequestSequence = (state.historyRequestSequence || 0) + 1;
    if (status) status.textContent = 'Cargando…';
    try {
      const res = await authFetch(`/api/v1/evaluations/history?${params}`, {
        headers: {}
      });
      if (!res.ok) throw new Error('No disponible');
      const { evaluations } = await res.json();
      if (sequence !== state.historyRequestSequence || !state.csrfToken) return;
      state.evalHistory = evaluations.map(item => ({
        id: item.evaluation_id,
        control: item.control_id,
        repo: `${item.repository}@${item.branch}`,
        status: item.status.toLowerCase(),
        time: new Date(item.evaluated_at).toLocaleString(),
        data: null
      }));
      renderHistoryList();
      if (status) status.textContent = evaluations.length === 100 ? 'Mostrando las 100 más recientes del período.' : `${evaluations.length} resultados`;
    } catch { if (sequence === state.historyRequestSequence && status) status.textContent = 'No se pudo cargar el historial.'; }
  }

  async function loadHistoricalEvaluation(record) {
    if (!record || !state.csrfToken) return;
    openEvaluatorForHistory();
    renderHistoricalLoading(record);
    try {
      const res = await authFetch(`/api/v1/evaluations/${encodeURIComponent(record.id)}`, {
        headers: {}
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      record.data = await res.json();
      renderEvaluationResult(record.data);
    } catch {
      renderHistoricalLoadFailure();
    }
  }

  function renderHistoricalLoading(record) {
    const container = document.getElementById('resultContainer');
    const banner = document.getElementById('resultBanner');
    if (!container || !banner) return;
    document.getElementById('btnDownloadEvaluationPdf').hidden = true;
    document.getElementById('btnDownloadEvaluationJson').hidden = true;
    document.getElementById('explanationPanel').hidden = true;
    document.getElementById('jsonPayloadBody').textContent = 'Cargando resultado...';
    banner.className = 'result-banner unknown';
    document.getElementById('resultBannerIcon').textContent = '…';
    document.getElementById('resultBannerTitle').textContent = 'Cargando auditoría anterior';
    document.getElementById('resultBannerBadge').textContent = record.control;
    renderAction('Recuperando la evidencia inmutable almacenada para esta evaluación.');
    container.classList.add('active');
    container.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }

  function renderHistoricalLoadFailure() {
    const banner = document.getElementById('resultBanner');
    if (!banner) return;
    banner.className = 'result-banner error';
    document.getElementById('resultBannerIcon').textContent = '!';
    document.getElementById('resultBannerTitle').textContent = 'No se pudo abrir la auditoría';
    document.getElementById('resultBannerBadge').textContent = 'REINTENTAR';
    renderAction('Actualiza la página e inicia sesión nuevamente. Si persiste, la evaluación puede no estar disponible para tu cuenta.');
  }

  function openEvaluatorForHistory() {
    // History is global. Always reveal the evaluator before rendering its detail.
    document.querySelector('.nav-item[data-view="evaluator"]')?.click();
  }

  function escapeHTML(value) {
    const node = document.createElement('span');
    node.textContent = String(value ?? '');
    return node.innerHTML;
  }

  function csvCell(value) {
    const text = String(value ?? '');
    // Prevent spreadsheet applications from interpreting exported audit data as formulas.
    const safe = /^[=+\-@]/.test(text) ? `'${text}` : text;
    return `"${safe.replaceAll('"', '""')}"`;
  }

  function exportHistoryCSV() {
    if (!state.csrfToken || !state.accessRole) { openAuthModal(); return; }
    if (state.evalHistory.length === 0) {
      alert('No hay evaluaciones para exportar.');
      return;
    }
    const header = ['evaluation_id', 'control_id', 'repository_branch', 'status', 'evaluated_at'];
    const rows = state.evalHistory.map(item => [item.id, item.control, item.repo, item.status.toUpperCase(), item.time]);
    const csv = [header, ...rows].map(row => row.map(csvCell).join(',')).join('\r\n');
    const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }));
    const link = document.createElement('a');
    link.href = url;
    link.download = `securecode-audit-history-${new Date().toISOString().slice(0, 10)}.csv`;
    link.click();
    URL.revokeObjectURL(url);
  }

  function renderHistoryList() {
    const list = document.getElementById('historyList');
    if (!list) return;
    if (!state.csrfToken || !state.accessRole) {
      list.innerHTML = `<div class="history-access-notice">Inicia sesión para consultar y exportar tus auditorías.</div>`;
      return;
    }

    if (state.evalHistory.length === 0) {
      list.innerHTML = `<div style="padding: 12px; font-size: 11px; color: var(--text-faint); text-align: center;">Sin evaluaciones previas</div>`;
      return;
    }

    list.innerHTML = state.evalHistory.map((item, idx) => `
      <div class="history-item" data-idx="${idx}">
        <div style="display:flex; align-items:center; gap:8px; overflow:hidden;">
          <span class="status-dot ${item.status}"></span>
          <span style="font-weight:600;">${escapeHTML(item.control)}</span>
          <span style="text-overflow:ellipsis; overflow:hidden; white-space:nowrap;">${escapeHTML(item.repo)}</span>
        </div>
        <span style="font-size:10px; color:var(--text-faint);">${item.time}</span>
      </div>
    `).join('');

    list.querySelectorAll('.history-item').forEach(el => {
      el.addEventListener('click', () => {
        const idx = el.dataset.idx;
        const record = state.evalHistory[idx];
        if (record && record.data) {
          openEvaluatorForHistory();
          renderEvaluationResult(record.data);
          document.querySelectorAll('.history-item').forEach(h => h.classList.remove('active'));
          el.classList.add('active');
        } else if (record) {
          loadHistoricalEvaluation(record);
          document.querySelectorAll('.history-item').forEach(h => h.classList.remove('active'));
          el.classList.add('active');
        }
      });
    });
  }

  function updateHistoryAccess() {
    const authenticated = Boolean(state.csrfToken && state.accessRole);
    const showHistory = authenticated && !isPlatformAdmin() && !isOrganizationOwner();
    const filter = document.getElementById('historyFilter');
    if (filter) filter.hidden = !showHistory;
    const exportButton = document.getElementById('btnExportHistory');
    if (exportButton) exportButton.hidden = !showHistory;
    const historyTitle = exportButton?.closest('.sidebar-section-title');
    if (historyTitle) historyTitle.hidden = !showHistory;
    const historyList = document.getElementById('historyList');
    if (historyList) historyList.hidden = !showHistory;
    renderHistoryList();
  }

  function updateEvaluatorAccess() {
    const authenticated = Boolean(state.csrfToken && state.accessRole);
    const button = document.getElementById('btnSubmitEval');
    const notice = document.getElementById('evaluatorAccessNotice');
    if (button) {
      button.disabled = false;
      button.setAttribute('aria-label', authenticated
        ? 'Evaluar repositorio'
        : 'Iniciar sesión para ejecutar una evaluación');
    }
    if (notice) notice.textContent = authenticated
      ? 'La evidencia se consulta en GitHub y se asocia a tu cuenta para mantener la trazabilidad.'
      : 'Inicia sesión para ejecutar una evaluación y guardar evidencia.';
  }

  // --- FinOps y Cuota de Consumo ---
  function initDashboard() {
    initFinOpsControls();
  }

  function initFinOpsControls() {
    const saveBudget = document.getElementById('btnSaveBudget');
    const budgetInput = document.getElementById('budgetLimitInput');
    const alertSelect = document.getElementById('budgetAlertSelect');
    saveBudget?.addEventListener('click', () => {
      const budget = Number(budgetInput?.value);
      if (!Number.isFinite(budget) || budget < 10) { document.getElementById('budgetFeedback').textContent = 'Ingresa un presupuesto de al menos $10 CLP.'; return; }
      saveFinOpsSettings(budget, Number(alertSelect?.value || 80), Boolean(document.getElementById('budgetAlertEnabled')?.checked));
    });
  }

  function updateFinOpsAccess() {
    const panel = document.getElementById('finopsPanel');
    const notice = document.getElementById('finopsAccessNotice');
    const allowed = isOrganizationOwner();
    if (panel) panel.hidden = !allowed;
    if (notice) {
      notice.hidden = allowed;
      notice.textContent = state.csrfToken
        ? 'Sólo el propietario de la organización puede administrar consumo y preferencias FinOps.'
        : 'Inicia sesión con el propietario de la organización para administrar consumo y preferencias FinOps.';
    }
  }

  async function loadFinOps() {
    updateFinOpsAccess();
    if (!isOrganizationOwner()) return;
    try {
      const response = await authFetch('/api/v1/finops', { headers: {} });
      if (!response.ok) throw new Error('No se pudo cargar el consumo.');
      state.finops = await response.json();
      renderFinOps(state.finops);
    } catch (error) {
      const feedback = document.getElementById('budgetFeedback');
      if (feedback) feedback.textContent = error.message;
    }
  }

  async function saveFinOpsSettings(budget, threshold, enabled) {
    const feedback = document.getElementById('budgetFeedback');
    if (!state.csrfToken) return;
    if (feedback) feedback.textContent = 'Guardando preferencia…';
    try {
      const response = await authFetch('/api/v1/finops', {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ budget_clp: budget, alert_threshold_pct: threshold, alert_enabled: enabled })
      });
      if (!response.ok) throw new Error(await getApiError(response, 'No se pudo guardar el control.'));
      state.finops = await response.json();
      renderFinOps(state.finops);
      if (feedback) feedback.textContent = 'Preferencia FinOps guardada. Requiere Cloud Billing para activar alertas de gasto reales.';
    } catch (error) {
      if (feedback) feedback.textContent = error.message;
    }
  }

  function renderFinOps(data) {
    document.getElementById('quotaUsedText').textContent = Number(data.evaluations_current_period).toLocaleString('es-CL');
    document.getElementById('quotaMaxText').textContent = Number(data.evaluations_all_time).toLocaleString('es-CL');
    document.getElementById('usageScopeLabel').textContent = data.scope === 'platform' ? 'Plataforma' : data.scope === 'organization' ? 'Organización' : 'Cuenta';
    document.getElementById('usagePeriodStart').textContent = new Date(data.period_start).toLocaleDateString('es-CL');
    document.getElementById('quotaPctText').textContent = 'Evaluaciones del período actual';
    document.getElementById('quotaBarFill').style.width = data.evaluations_all_time ? Math.min(100, Math.round((data.evaluations_current_period / data.evaluations_all_time) * 100)) + '%' : '0%';
    document.getElementById('budgetLimitInput').value = String(data.budget_clp);
    document.getElementById('budgetAlertSelect').value = String(data.alert_threshold_pct);
    document.getElementById('budgetAlertEnabled').checked = Boolean(data.alert_enabled);
    document.getElementById('billingStatusBadge').textContent = 'SIN CONEXIÓN';
    document.getElementById('projectedChargeText').textContent = 'No disponible';
  }

  // --- Informe de gestión de la organización ---
  function initManagementReport() {
    document.getElementById('btnRefreshManagementReport')?.addEventListener('click', loadManagementReport);
    document.getElementById('btnDownloadManagementReport')?.addEventListener('click', downloadManagementReport);
    document.getElementById('btnPrintManagementReport')?.addEventListener('click', () => window.print());
    updateManagementReportAccess();
  }

  function updateManagementReportAccess() {
    const panel = document.getElementById('managementReportPanel');
    const notice = document.getElementById('managementReportAccessNotice');
    const allowed = isOrganizationOwner();
    if (panel) panel.hidden = !allowed;
    if (notice) {
      notice.hidden = allowed;
      notice.textContent = state.csrfToken
        ? 'Sólo el propietario de la organización puede generar este informe.'
        : 'Inicia sesión como propietario de la organización para generar el informe de gestión.';
    }
  }

  async function loadManagementReport() {
    updateManagementReportAccess();
    if (!isOrganizationOwner()) return;
    try {
      const response = await authFetch('/api/v1/management-report', {
        headers: {}
      });
      if (!response.ok) throw new Error(await getApiError(response, 'No se pudo generar el informe de gestión.'));
      state.managementReport = await response.json();
      renderManagementReport(state.managementReport);
    } catch (error) {
      const notice = document.getElementById('managementReportAccessNotice');
      if (notice) {
        notice.hidden = false;
        notice.textContent = error.message;
      }
    }
  }

  function reportCell(value) {
    return `<td>${escapeHTML(String(value ?? '—'))}</td>`;
  }

  function renderManagementReport(report) {
    const summary = report.summary || {};
    const subscription = report.subscription || {};
    const period = report.period || {};
    document.getElementById('managementReportOrganization').textContent = report.organization?.name || '—';
    document.getElementById('managementReportGeneratedAt').textContent = report.generated_at
      ? new Date(report.generated_at).toLocaleString('es-CL') : '—';
    document.getElementById('reportEvaluationsTotal').textContent = String(summary.evaluations_all_time ?? 0);
    document.getElementById('reportPeriodEvaluations').textContent = String(summary.evaluations_current_period ?? 0);
    document.getElementById('reportPeriodLabel').textContent = period.label || 'Período actual';
    document.getElementById('reportConformanceRate').textContent = summary.conformance_rate_pct == null
      ? '—' : `${summary.conformance_rate_pct}%`;
    document.getElementById('reportStatusBreakdown').textContent = `PASS ${summary.pass_count ?? 0} · FAIL ${summary.fail_count ?? 0} · UNKNOWN ${summary.unknown_count ?? 0}`;
    document.getElementById('reportAnalystCount').textContent = `${summary.active_analysts ?? 0} Analyst activos`;
    document.getElementById('reportRepositoryCount').textContent = `${summary.unique_authorized_repositories ?? 0} repositorios autorizados`;
    document.getElementById('reportPlanName').textContent = subscription.plan_name || '—';
    document.getElementById('reportPlanPeriod').textContent = subscription.expires_at
      ? `${new Date(subscription.expires_at) <= new Date() ? 'Venció' : 'Vigente hasta'} ${new Date(subscription.expires_at).toLocaleDateString('es-CL')}` : 'Sin período informado';

    const controls = report.by_control || [];
    const repositories = report.by_repository || [];
    const recent = report.recent_evaluations || [];
    document.getElementById('reportControlsBody').innerHTML = controls.length
      ? controls.map(row => `<tr>${reportCell(row.control_id)}${reportCell(row.total)}${reportCell(row.pass)}${reportCell(row.fail)}${reportCell(row.unknown)}</tr>`).join('')
      : '<tr><td colspan="5">Aún no hay evaluaciones para este informe.</td></tr>';
    document.getElementById('reportRepositoriesBody').innerHTML = repositories.length
      ? repositories.map(row => `<tr>${reportCell(row.repository)}${reportCell(row.total)}${reportCell(row.pass)}${reportCell(row.fail)}${reportCell(row.unknown)}</tr>`).join('')
      : '<tr><td colspan="5">Aún no hay repositorios evaluados.</td></tr>';
    document.getElementById('reportRecentBody').innerHTML = recent.length
      ? recent.map(row => `<tr>${reportCell(new Date(row.evaluated_at).toLocaleString('es-CL'))}${reportCell(row.control_id)}${reportCell(`${row.repository} (${row.branch})`)}${reportCell(row.status)}${reportCell(row.requested_by)}</tr>`).join('')
      : '<tr><td colspan="5">Aún no hay evaluaciones persistidas.</td></tr>';
  }

  function csvEscape(value) {
    return `"${String(value ?? '').replaceAll('"', '""')}"`;
  }

  function downloadManagementReport() {
    const report = state.managementReport;
    if (!report) return;
    const rows = [
      ['Informe de gestión', report.organization?.name || ''],
      ['Generado', report.generated_at || ''],
      ['Período', report.period?.label || ''],
      [],
      ['Control', 'Total', 'PASS', 'FAIL', 'UNKNOWN'],
      ...(report.by_control || []).map(row => [row.control_id, row.total, row.pass, row.fail, row.unknown]),
      [],
      ['Repositorio', 'Total', 'PASS', 'FAIL', 'UNKNOWN'],
      ...(report.by_repository || []).map(row => [row.repository, row.total, row.pass, row.fail, row.unknown])
    ];
    const blob = new Blob(['\uFEFF' + rows.map(row => row.map(csvEscape).join(';')).join('\n')], { type: 'text/csv;charset=utf-8' });
    const link = document.createElement('a');
    link.href = URL.createObjectURL(blob);
    link.download = `securecode-informe-gestion-${new Date().toISOString().slice(0, 10)}.csv`;
    link.click();
    URL.revokeObjectURL(link.href);
  }

  // --- Ciclo de suscripción administrado por el propietario de la organización ---
  function initSubscription() {
    document.getElementById('webpaySandboxForm')?.addEventListener('submit', startWebpaySandbox);
    document.getElementById('btnStartPremiumUpgrade')?.addEventListener('click', startPremiumUpgrade);
    document.getElementById('subscriptionConfirmCheckbox')?.addEventListener('change', event => {
      const confirm = document.getElementById('btnConfirmSubscriptionChange');
      if (confirm) confirm.disabled = !event.target.checked;
    });
    document.getElementById('btnCancelSubscriptionChange')?.addEventListener('click', clearSubscriptionConfirmation);
    document.getElementById('btnConfirmSubscriptionChange')?.addEventListener('click', confirmSubscriptionChange);
    updateSubscriptionAccess();
  }

  function updateSubscriptionAccess() {
    const panel = document.getElementById('subscriptionPanel');
    const notice = document.getElementById('subscriptionAccessNotice');
    const allowed = isOrganizationOwner();
    if (panel) panel.hidden = !allowed;
    if (notice) {
      notice.hidden = allowed;
      notice.textContent = state.csrfToken
        ? 'Sólo el propietario de la organización puede administrar el plan y el SLA.'
        : 'Inicia sesión con el propietario de la organización para administrar el plan y el SLA.';
    }
  }

  async function loadSubscription() {
    updateSubscriptionAccess();
    if (!isOrganizationOwner()) return;
    loadWebpaySandbox();
    try {
      const headers = {};
      const results = await Promise.all([
        authFetch('/api/v1/subscription', { headers }),
        authFetch('/api/v1/subscription/history?limit=20', { headers }),
        authFetch('/api/v1/billing/transactions?limit=10', { headers })
      ]);
      if (!results[0].ok) throw new Error('No se pudo cargar la suscripción.');
      state.subscriptionData = await results[0].json();
      renderSubscription(state.subscriptionData);
      renderSubscriptionHistory(results[1].ok ? await results[1].json() : []);
      renderBillingTransactions(results[2].ok ? await results[2].json() : []);
      handleBillingReturnParams();
    } catch (error) {
      const status = document.getElementById('planSaveStatus');
      if (status) status.textContent = error.message;
    }
  }

  async function startWebpaySandbox(event) {
    event.preventDefault();
    const feedback = document.getElementById('webpaySandboxFeedback');
    const button = document.getElementById('webpaySandboxButton');
    button.disabled = true;
    feedback.textContent = 'Conectando con Webpay de prueba…';
    try {
      const response = await authFetch('/api/v1/webpay/sandbox', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ amount: Number(document.getElementById('webpayAmount').value) })
      });
      if (!response.ok) throw new Error(await getApiError(response, 'No se pudo iniciar la prueba.'));
      const data = await response.json();
      if (data.url !== 'https://webpay3gint.transbank.cl/webpayserver/initTransaction') throw new Error('Destino de Webpay inválido.');
      const form = document.createElement('form');
      form.method = 'POST'; form.action = data.url;
      const token = document.createElement('input');
      token.type = 'hidden'; token.name = 'token_ws'; token.value = data.token;
      form.appendChild(token); document.body.appendChild(form); form.submit();
    } catch (error) {
      feedback.textContent = error.message;
      button.disabled = false;
    }
  }

  async function loadWebpaySandbox() {
    const panel = document.getElementById('webpaySandboxPanel');
    const feedback = document.getElementById('webpaySandboxFeedback');
    try {
      const response = await authFetch('/api/v1/webpay/sandbox');
      if (!response.ok || !(await response.json()).enabled) return;
      panel.hidden = false;
      const params = new URLSearchParams(location.search);
      const receipt = params.get('webpay_result');
      if (receipt) {
        history.replaceState(null, '', location.pathname);
        switchView('subscription', 'Plan & Niveles de Servicio (SLA)');
        const resultResponse = await authFetch('/api/v1/webpay/sandbox/result?receipt=' + encodeURIComponent(receipt));
        if (!resultResponse.ok) throw new Error('No fue posible validar el resultado de la prueba.');
        const result = await resultResponse.json();
        feedback.textContent = result.approved
          ? `Pago de prueba aprobado por Transbank: $${result.amount.toLocaleString('es-CL')} CLP. Orden ${result.order}. No se realizó ningún cobro.`
          : `Pago de prueba no aprobado. Estado: ${result.status}. Orden ${result.order}.`;
      } else if (params.has('webpay')) {
        history.replaceState(null, '', location.pathname);
        switchView('subscription', 'Plan & Niveles de Servicio (SLA)');
        feedback.textContent = params.get('webpay') === 'cancelled'
          ? 'La prueba fue cancelada o no se completó.'
          : 'No se pudo confirmar el resultado con Transbank. El pago no se ha validado.';
      }
    } catch (error) {
      if (feedback) feedback.textContent = error.message;
    }
  }

  function formatSubscriptionDate(value) {
    return new Date(value).toLocaleDateString('es-CL', { year: 'numeric', month: 'short', day: 'numeric', timeZone: 'UTC' });
  }

  function planLabel(id) {
    return id === 'premium' ? 'Premium' : id === 'pro' ? 'Pro' : '—';
  }

  function renderSubscription(subscription) {
    const activePlan = subscription.catalog.find(plan => plan.id === subscription.plan_id);
    if (!activePlan) return;
    document.getElementById('activePlanName').textContent = activePlan.name;
    const statusLabels = { active: 'Vigente', expired: 'Vencido', future: 'Aún no vigente' };
    const expiresLabel = subscription.billing_mode === 'commercial_billable' ? new Date(new Date(subscription.expires_at).getTime() - 86400000).toISOString() : subscription.expires_at;
    document.getElementById('subscriptionPeriodText').textContent = `${statusLabels[subscription.status] || 'Estado no disponible'} · Desde ${formatSubscriptionDate(subscription.started_at)} hasta ${formatSubscriptionDate(expiresLabel)}`;
    document.getElementById('activePlanFeatures').innerHTML = activePlan.features.map(feature => '<li>✓ ' + escapeHTML(feature) + '</li>').join('');
    const commercial = subscription.billing_mode === 'commercial_billable';
    document.getElementById('billingModeBadge').textContent = commercial ? 'COMERCIAL · SIN COBRO AUTOMÁTICO' : 'DEMO · SIN COBRO';
    document.getElementById('subscriptionBillingDisclaimer').textContent = commercial ? 'Tu plan comercial no genera cobros automáticos. La prueba de Webpay no cambia el plan.' : 'La suscripción de demostración no genera cargos. La prueba de Webpay no cambia el plan.';
    const changeStatus = document.getElementById('subscriptionChangeStatus');
    const changeHelp = document.getElementById('subscriptionChangeHelp');
    const planStatus = document.getElementById('planSaveStatus');
    if (subscription.can_change) {
      changeStatus.textContent = 'Cambio disponible';
      changeHelp.textContent = 'Puedes confirmar un cambio de plan para iniciar un nuevo período de 30 días.';
      planStatus.textContent = 'Cambio de plan disponible';
    } else if (commercial) {
      changeStatus.textContent = 'Plan comercial';
      changeHelp.textContent = 'Los cambios del plan comercial se coordinan con administración.';
      planStatus.textContent = 'Administrado por la plataforma';
    } else {
      changeStatus.textContent = 'Período bloqueado';
      changeHelp.textContent = 'Próximo cambio disponible: ' + formatSubscriptionDate(subscription.next_change_at) + '.';
      planStatus.textContent = 'Un cambio por cada período de 30 días';
    }
    const options = document.getElementById('planOptions');
    const card = document.getElementById('premiumUpgradeCard');
    const summary = document.getElementById('premiumUpgradeSummary');
    const upgradeBtn = document.getElementById('btnStartPremiumUpgrade');
    const premiumPlan = subscription.catalog.find(plan => plan.id === 'premium');
    if (card && summary && upgradeBtn && premiumPlan) {
      card.hidden = false;
      if (subscription.plan_id === 'pro') {
        summary.innerHTML = '<div><b>Plan actual: Pro → Solicitado: Premium</b><span>$' + Number(premiumPlan.price_clp).toLocaleString('es-CL') + ' CLP · período de 30 días (Webpay Plus Sandbox)</span></div><ul>' + premiumPlan.features.map(feature => '<li>✓ ' + escapeHTML(feature) + '</li>').join('') + '</ul>';
        upgradeBtn.hidden = false;
        upgradeBtn.style.display = '';
        upgradeBtn.disabled = false;
        upgradeBtn.textContent = 'Cambiar a Premium';
      } else {
        summary.innerHTML = '<div><b>Tu organización ya cuenta con el plan Premium activo.</b><span>Hasta ' + Number(premiumPlan.analyst_limit) + ' Analyst habilitados.</span></div>';
        upgradeBtn.hidden = true;
        upgradeBtn.style.display = 'none';
      }
    }
    const details = document.getElementById('planDetails');
    options.innerHTML = subscription.catalog.map(plan => {
      const active = plan.id === subscription.plan_id;
      const disabled = active || !subscription.can_change;
      const stateLabel = active ? `Plan registrado · ${statusLabels[subscription.status] || 'estado no disponible'}` : subscription.can_change ? 'Disponible para cambio' : 'Disponible al finalizar el período';
      return '<button type="button" class="plan-option ' + (active ? 'active' : '') + '" data-plan-id="' + escapeHTML(plan.id) + '" ' + (disabled ? 'disabled' : '') + '><b>' + escapeHTML(plan.name) + '</b><span>' + (commercial ? 'Precio según acuerdo' : '$' + Number(plan.price_clp).toLocaleString('es-CL') + ' CLP/mes') + '</span><small>' + stateLabel + '</small></button>';
    }).join('');
    options.querySelectorAll('[data-plan-id]').forEach(button => button.addEventListener('click', () => prepareSubscriptionConfirmation(button.dataset.planId)));
    details.innerHTML = '<div><b>' + escapeHTML(activePlan.name) + '</b><span>' + (commercial ? 'Precio según acuerdo comercial' : '$' + Number(activePlan.price_clp).toLocaleString('es-CL') + ' CLP/mes · proyección ES2') + '</span></div><ul>' + activePlan.features.map(feature => '<li>✓ ' + escapeHTML(feature) + '</li>').join('') + '</ul>';
  }

  function showPremiumUpgradeBanner(message) {
    const banner = document.getElementById('premiumUpgradeBanner');
    if (!banner) return;
    banner.textContent = message;
    banner.hidden = false;
  }

  function handleBillingReturnParams() {
    const params = new URLSearchParams(location.search);
    const billingStatus = params.get('billing_status');
    if (!billingStatus) return;
    const order = params.get('order') || '';
    history.replaceState(null, '', location.pathname);
    switchView('subscription', 'Plan & Niveles de Servicio (SLA)');
    const messages = {
      applied: 'Tu organización ha actualizado correctamente su suscripción al plan Premium.' + (order ? ' Orden ' + order + '.' : ''),
      rejected: 'El pago no pudo ser autorizado. Tu organización conserva su plan actual.' + (order ? ' Orden ' + order + '.' : ''),
      cancelled: 'La operación fue cancelada. No se realizaron cambios en tu suscripción.',
      reconciliation_required: 'El pago fue autorizado pero está pendiente de conciliación. No pagues nuevamente.' + (order ? ' Orden ' + order + '.' : ''),
      unknown: 'No se pudo confirmar el resultado con Transbank. Tu organización conserva su plan actual.'
    };
    showPremiumUpgradeBanner(messages[billingStatus] || messages.unknown);
  }

  function renderBillingTransactions(transactions) {
    const wrap = document.getElementById('billingTransactionsWrap');
    const body = document.getElementById('billingTransactionsBody');
    if (!wrap || !body) return;
    if (!Array.isArray(transactions) || transactions.length === 0) {
      wrap.hidden = true;
      return;
    }
    wrap.hidden = false;
    body.innerHTML = transactions.map(tx => (
      '<tr>' +
      '<td style="padding: 10px 12px;"><code>' + escapeHTML(tx.buy_order) + '</code></td>' +
      '<td style="padding: 10px 12px; white-space: nowrap;">' + escapeHTML(planLabel(tx.from_plan_id)) + ' → ' + escapeHTML(planLabel(tx.to_plan_id)) + '</td>' +
      '<td style="padding: 10px 12px; white-space: nowrap;">$' + Number(tx.amount_clp).toLocaleString('es-CL') + ' ' + escapeHTML(tx.currency) + '</td>' +
      '<td style="padding: 10px 12px;"><span class="banner-badge">' + escapeHTML(tx.status) + '</span></td>' +
      '<td style="padding: 10px 12px;">' + (tx.is_sandbox ? 'Sandbox' : 'Producción') + '</td>' +
      '<td style="padding: 10px 12px; white-space: nowrap;">' + formatSubscriptionDate(tx.created_at) + '</td>' +
      '</tr>'
    )).join('');
  }

  async function startPremiumUpgrade() {
    const button = document.getElementById('btnStartPremiumUpgrade');
    if (!button || button.disabled) return;
    button.disabled = true;
    button.textContent = 'Conectando con Webpay…';
    showPremiumUpgradeBanner('Creando transacción segura en Webpay Plus Sandbox…');
    try {
      const response = await authFetch('/api/v1/billing/upgrades/premium', { method: 'POST' });
      if (!response.ok) throw new Error(await getApiError(response, 'No se pudo iniciar el cambio a Premium.'));
      const data = await response.json();
      if (data.url !== 'https://webpay3gint.transbank.cl/webpayserver/initTransaction') {
        throw new Error('Destino de Webpay inválido.');
      }
      const form = document.createElement('form');
      form.method = 'POST';
      form.action = data.url;
      const token = document.createElement('input');
      token.type = 'hidden';
      token.name = 'token_ws';
      token.value = data.token;
      form.appendChild(token);
      document.body.appendChild(form);
      form.submit();
    } catch (error) {
      showPremiumUpgradeBanner(error.message);
      button.disabled = false;
      button.textContent = 'Cambiar a Premium';
    }
  }

  function prepareSubscriptionConfirmation(planId) {
    const subscription = state.subscriptionData;
    const selected = subscription?.catalog.find(plan => plan.id === planId);
    if (!subscription || !selected || !subscription.can_change) return;
    state.pendingSubscriptionPlan = planId;
    document.getElementById('subscriptionConfirmTitle').textContent = 'Confirmar plan ' + selected.name;
    document.getElementById('subscriptionConfirmDescription').textContent = 'El plan ' + selected.name + ' quedará vigente por 30 días desde la confirmación. El cambio se registrará en tu historial.';
    document.getElementById('subscriptionConfirmCheckbox').checked = false;
    document.getElementById('btnConfirmSubscriptionChange').disabled = true;
    document.getElementById('subscriptionConfirmPanel').hidden = false;
  }

  function clearSubscriptionConfirmation() {
    state.pendingSubscriptionPlan = null;
    const panel = document.getElementById('subscriptionConfirmPanel');
    if (panel) panel.hidden = true;
  }

  async function confirmSubscriptionChange() {
    if (!state.pendingSubscriptionPlan) return;
    const status = document.getElementById('planSaveStatus');
    try {
      const response = await authFetch('/api/v1/subscription', {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ plan_id: state.pendingSubscriptionPlan, confirmation: true })
      });
      if (!response.ok) throw new Error(await getApiError(response, 'No se pudo cambiar el plan.'));
      clearSubscriptionConfirmation();
      state.subscriptionData = await response.json();
      renderSubscription(state.subscriptionData);
      await loadSubscription();
      if (status) status.textContent = 'Cambio confirmado y registrado.';
    } catch (error) {
      if (status) status.textContent = error.message;
    }
  }

  // --- Enterprise Trial no facturable ---
  function initEnterpriseTrial() {
    const confirmation = document.getElementById('enterpriseTrialConfirmation');
    const activateForm = document.getElementById('enterpriseTrialActivateForm');
    const repositoryForm = document.getElementById('enterpriseTrialRepositoryForm');
    confirmation?.addEventListener('change', event => {
      const button = document.getElementById('btnActivateEnterpriseTrial');
      if (button) button.disabled = !event.target.checked;
    });
    activateForm?.addEventListener('submit', activateEnterpriseTrial);
    repositoryForm?.addEventListener('submit', addEnterpriseTrialRepository);
  }

  async function loadEnterpriseTrial() {
    if (state.accessRole === 'viewer') return;
    if (!state.csrfToken) return;
    try {
      const response = await authFetch('/api/v1/enterprise-trial', { headers: {} });
      if (!response.ok) throw new Error(await getApiError(response, 'No se pudo cargar el Enterprise Trial.'));
      state.enterpriseTrial = await response.json();
      renderEnterpriseTrial(state.enterpriseTrial);
    } catch (error) {
      const feedback = document.getElementById('enterpriseTrialFeedback');
      if (feedback) feedback.textContent = error.message;
    }
  }

  function renderEnterpriseTrial(trial) {
    const status = document.getElementById('enterpriseTrialStatus');
    const inactive = document.getElementById('enterpriseTrialNotStarted');
    const active = document.getElementById('enterpriseTrialActive');
    const feedback = document.getElementById('enterpriseTrialFeedback');
    if (!trial || !status || !inactive || !active) return;
    inactive.hidden = trial.status !== 'not_started';
    active.hidden = trial.status !== 'active';
    if (trial.status === 'not_started') {
      status.textContent = 'Disponible una vez';
      if (feedback) feedback.textContent = 'Actívalo sólo si deseas probar los límites Enterprise. La suscripción actual no cambia.';
      return;
    }
    if (trial.status === 'expired') {
      status.textContent = 'Trial finalizado';
      if (feedback) feedback.textContent = 'El trial fue utilizado y venció. No se realiza ningún cobro ni renovación.';
      return;
    }
    const remainingDays = Math.max(0, Math.ceil((new Date(trial.expires_at).getTime() - Date.now()) / 86400000));
    status.textContent = 'Activo · sin cobro';
    document.getElementById('enterpriseTrialDays').textContent = remainingDays + ' días';
    document.getElementById('enterpriseTrialRepositories').textContent = trial.repositories_used + ' / ' + trial.repository_limit;
    document.getElementById('enterpriseTrialEvaluations').textContent = trial.evaluations_used + ' / ' + trial.evaluation_limit;
    document.getElementById('enterpriseTrialRepositoriesList').innerHTML = trial.repositories.length
      ? trial.repositories.map(item => '<code>' + escapeHTML(item) + '</code>').join('')
      : '<span>Aún no hay repositorios autorizados.</span>';
    const repositoryInput = document.getElementById('enterpriseTrialRepository');
    if (repositoryInput) repositoryInput.disabled = trial.repositories_remaining === 0;
    if (feedback) feedback.textContent = 'Vence el ' + formatSubscriptionDate(trial.expires_at) + '. Para evaluar, usa uno de estos repositorios y una clave de idempotencia.';
  }

  async function activateEnterpriseTrial(event) {
    event.preventDefault();
    const confirmed = Boolean(document.getElementById('enterpriseTrialConfirmation')?.checked);
    const feedback = document.getElementById('enterpriseTrialFeedback');
    if (!confirmed) return;
    if (feedback) feedback.textContent = 'Activando trial…';
    try {
      const response = await authFetch('/api/v1/enterprise-trial', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ confirmation: true })
      });
      if (!response.ok) throw new Error(await getApiError(response, 'No se pudo activar el trial.'));
      state.enterpriseTrial = await response.json();
      renderEnterpriseTrial(state.enterpriseTrial);
    } catch (error) {
      if (feedback) feedback.textContent = error.message;
    }
  }

  async function addEnterpriseTrialRepository(event) {
    event.preventDefault();
    const input = document.getElementById('enterpriseTrialRepository');
    const repository = input?.value.trim();
    const feedback = document.getElementById('enterpriseTrialFeedback');
    if (!repository) return;
    if (feedback) feedback.textContent = 'Autorizando repositorio…';
    try {
      const response = await authFetch('/api/v1/enterprise-trial/repositories', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ repository })
      });
      if (!response.ok) throw new Error(await getApiError(response, 'No se pudo autorizar el repositorio.'));
      state.enterpriseTrial = await response.json();
      if (input) input.value = '';
      renderEnterpriseTrial(state.enterpriseTrial);
    } catch (error) {
      if (feedback) feedback.textContent = error.message;
    }
  }

  function renderSubscriptionHistory(events) {
    const body = document.getElementById('subscriptionHistoryBody');
    if (!body) return;
    body.innerHTML = events.map(event => '<tr><td>' + formatSubscriptionDate(event.occurred_at) + '</td><td>' + (event.event_type === 'initialized' ? 'Suscripción inicializada' : 'Cambio confirmado') + '</td><td>' + planLabel(event.previous_plan_id) + '</td><td>' + planLabel(event.new_plan_id) + '</td><td>' + formatSubscriptionDate(event.effective_from) + ' — ' + formatSubscriptionDate(event.effective_until) + '</td></tr>').join('') || '<tr><td colspan="5">Aún no hay cambios confirmados.</td></tr>';
  }

  function incrementUsedQuota() {
    loadFinOps();
  }

  function updateQuotaUI() {
    if (state.finops) renderFinOps(state.finops);
  }

  // --- Administración del cliente: propietario y Analyst ---
  function updateOrganizationPasswordStrategy() {
    const selected = document.querySelector('input[name="passwordStrategy"]:checked');
    const group = document.getElementById('passwordInputGroup');
    const password = document.getElementById('organizationMemberPassword');
    if (!selected || !group || !password) return;
    const generate = selected.value === 'generate';
    group.hidden = generate;
    password.required = !generate;
    if (generate) password.value = '';
  }

  function initOrganizationConsole() {
    document.getElementById('organizationMemberRole')?.addEventListener('change', renderOrganizationMembers);
    document.getElementById('btnRefreshOrganization')?.addEventListener('click', refreshOrganization);
    document.querySelectorAll('input[name="passwordStrategy"]').forEach((radio) => {
      radio.addEventListener('change', updateOrganizationPasswordStrategy);
    });
    updateOrganizationPasswordStrategy();
    document.getElementById('createOrganizationMemberForm')?.addEventListener('submit', createOrganizationAnalyst);
    document.getElementById('organizationRepositoryAuthorizationForm')?.addEventListener('submit', saveOrganizationRepositoryAuthorization);
  }

  // --- Panel de contraseña temporal para Organization Owner ---
  function openOrganizationPasswordPanel(username, tempPassword) {
    const panel = document.getElementById('organizationPasswordPanel');
    if (!panel) return;
    document.getElementById('panelAnalystUsername').textContent = username;
    document.getElementById('panelTempPassword').textContent = tempPassword;
    panel.hidden = false;
    // Focus into the panel for accessibility
    panel.focus();
  }

  function closeOrganizationPasswordPanel() {
    const panel = document.getElementById('organizationPasswordPanel');
    if (panel) panel.hidden = true;
  }

  function copyOrganizationPassword() {
    const tempPasswordText = document.getElementById('panelTempPassword').textContent;
    if (!tempPasswordText) return;
    navigator.clipboard.writeText(tempPasswordText).then(() => {
      const btn = document.getElementById('orgPasswordCopyBtn');
      const originalText = btn.textContent;
      btn.textContent = '¡Copiado!';
      setTimeout(() => { btn.textContent = originalText; }, 2000);
    });
  }

  // Event listeners for the password panel
  document.getElementById('orgPasswordPanelCloseBtn')?.addEventListener('click', closeOrganizationPasswordPanel);
  document.getElementById('orgPasswordCopyBtn')?.addEventListener('click', copyOrganizationPassword);
  // Close panel when clicking outside
  document.getElementById('organizationPasswordPanel')?.addEventListener('click', (e) => {
    if (e.target.id === 'organizationPasswordPanel') closeOrganizationPasswordPanel();
  });

  function setOrganizationFeedback(message = '', tone = '') {
    const feedback = document.getElementById('organizationMemberFeedback');
    if (feedback) { feedback.textContent = message; feedback.dataset.tone = tone; }
  }

  function setOrganizationRepositoryFeedback(message = '', tone = '') {
    const feedback = document.getElementById('organizationRepositoryFeedback');
    if (feedback) { feedback.textContent = message; feedback.dataset.tone = tone; }
  }

  async function refreshOrganization() {
    const panel = document.getElementById('organizationPanel');
    const notice = document.getElementById('organizationAccessNotice');
    const passwordPanel = document.getElementById('organizationPasswordPanel');
    if (!panel || !notice || !passwordPanel) return;
    if (!['organization_owner','organization_admin'].includes(state.accessRole)) {
      panel.hidden = true;
      notice.hidden = false;
      notice.textContent = state.csrfToken ? 'Sólo el propietario de la organización puede administrar el equipo.' : 'Inicia sesión con el propietario de la organización para administrar el equipo.';
      if (passwordPanel) passwordPanel.hidden = true;
      return;
    }
    try {
      const headers = {};
      const [membersResult, authorizationsResult, entitlementsResult] = await Promise.all([
        authFetch('/api/v1/organization/members', { headers }),
        authFetch('/api/v1/organization/repository-authorizations', { headers }),
        authFetch('/api/v1/organization/analyst-entitlements', { headers })
      ]);
      if (!membersResult.ok) throw new Error(await getApiError(membersResult, 'No se pudo cargar el equipo.'));
      state.organizationMembers = await membersResult.json();
      // Verificar si algún Analyst recién creado tiene contraseña temporal para mostrar el panel
      const recentlyCreatedWithTemp = state.organizationMembers.find(m => m.temporary_password);
      if (recentlyCreatedWithTemp) {
        openOrganizationPasswordPanel(recentlyCreatedWithTemp.username, recentlyCreatedWithTemp.temporary_password);
      }
      if (!authorizationsResult.ok) throw new Error(await getApiError(authorizationsResult, 'No se pudieron cargar los repositorios.'));
      state.organizationAuthorizations = await authorizationsResult.json();
      state.organizationAnalystEntitlements = await entitlementsResult.json();
      renderOrganizationMembers();
      renderOrganizationAuthorizations();
      panel.hidden = false;
      notice.hidden = true;
      // Ocultar panel de contraseña después de un breve período o acción del usuario
      // (se mantiene visible hasta que el Owner la cierre o copie la contraseña)
    } catch (error) {
      panel.hidden = true;
      notice.hidden = false;
      notice.textContent = error.message;
      if (passwordPanel) passwordPanel.hidden = true;
    }
  }

  function renderOrganizationMembers() {
    const body = document.getElementById('organizationMembersBody');
    const select = document.getElementById('organizationAuthorizationUserId');
    const quota = document.getElementById('organizationAnalystQuota');
    const createButton = document.getElementById('btnCreateOrganizationAnalyst');
    if (!body || !select) return;
    const members = state.organizationMembers || [];
    const entitlement = state.organizationAnalystEntitlements;
    const adminOption = document.getElementById('organizationAdminRoleOption');
    if (adminOption) adminOption.hidden = !isOrganizationOwner();
    if (quota && entitlement) {
      quota.textContent = `Cupos Analyst: ${entitlement.active_analysts} de ${entitlement.analyst_limit} utilizados (${entitlement.source}).`;
    }
    if (createButton && entitlement) {
      const exhausted = document.getElementById('organizationMemberRole')?.value === 'analyst' && entitlement.analysts_remaining <= 0;
      createButton.disabled = exhausted;
      createButton.title = exhausted ? 'No quedan cupos disponibles para crear Analyst.' : '';
    }
    body.innerHTML = members.map(member => {
      const owner = member.role === 'organization_owner';
      const protectedMember = owner || (member.role === 'organization_admin' && !isOrganizationOwner());
      const action = protectedMember ? '<span class="admin-helper">Protegido</span>' : `<div class="admin-action-group"><button type="button" class="btn-inline-danger" data-organization-member="${escapeHTML(member.id)}" data-active="${member.active}">${member.active ? 'Desactivar' : 'Activar'}</button><button type="button" class="btn-copy" data-organization-reset="${escapeHTML(member.id)}" data-organization-username="${escapeHTML(member.username)}">Restablecer</button></div>`;
      const labels = {organization_owner: 'Propietario', organization_admin: 'Administrador', analyst: 'Analista', viewer: 'Solo lectura'};
      return `<tr><td>${escapeHTML(member.username)}</td><td>${escapeHTML(labels[member.role] || member.role)}</td><td>${member.active ? 'Activo' : 'Desactivado'}</td><td>${action}</td></tr>`;
    }).join('') || '<tr><td colspan="4">No hay miembros.</td></tr>';
    body.querySelectorAll('[data-organization-member]').forEach(button => button.addEventListener('click', () => updateOrganizationAnalyst(button)));
    body.querySelectorAll('[data-organization-reset]').forEach(button => button.addEventListener('click', () => openOrganizationPasswordReset(button)));
    const analysts = members.filter(member => member.role === 'analyst' && member.active);
    select.innerHTML = analysts.map(member => `<option value="${escapeHTML(member.id)}">${escapeHTML(member.username)}</option>`).join('') || '<option value="">No hay Analyst activos</option>';
  }

  function renderOrganizationAuthorizations() {
    const body = document.getElementById('organizationAuthorizationsBody');
    if (!body) return;
    body.innerHTML = (state.organizationAuthorizations || []).map(item => `<tr><td>${escapeHTML(item.username || item.user_id)}</td><td><code>${escapeHTML(item.repository)}</code></td><td>${item.active ? 'Activa' : 'Revocada'}</td><td><button type="button" class="btn-copy" data-organization-authorization="${escapeHTML(item.id)}" data-active="${item.active}">${item.active ? 'Revocar' : 'Reactivar'}</button></td></tr>`).join('') || '<tr><td colspan="4">Aún no hay repositorios autorizados.</td></tr>';
    body.querySelectorAll('[data-organization-authorization]').forEach(button => button.addEventListener('click', () => updateOrganizationAuthorization(button)));
  }

  async function createOrganizationAnalyst(event) {
    event.preventDefault();
    const username = document.getElementById('organizationMemberUsername').value.trim();
    const selectedStrategy = document.querySelector('input[name="passwordStrategy"]:checked');
    if (!selectedStrategy) { setOrganizationFeedback('Seleccione una estrategia de contraseña.', 'error'); return; }

    // Validate password only when strategy is "defined"
    if (selectedStrategy.value === 'defined') {
      const password = document.getElementById('organizationMemberPassword').value;
      if (!Object.values(passwordRules(password)).every(Boolean)) { setOrganizationFeedback('La contraseña debe cumplir la política de seguridad.', 'error'); return; }
    }

    const passwordInput = document.getElementById('organizationMemberPassword');
    const password = selectedStrategy.value === 'defined' ? passwordInput.value : null;

    try {
      const role = document.getElementById('organizationMemberRole').value;
      const res = await authFetch('/api/v1/organization/members', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ username, password, role, generate_temp: selectedStrategy.value === 'generate' }) });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'No se pudo crear el integrante.');

      // Show temporary password panel if the system generated it
      if (data.temporary_password) {
        openOrganizationPasswordPanel(data.username, data.temporary_password);
      } else {
        event.target.reset(); setOrganizationFeedback('Integrante creado. Entrega la contraseña temporal por un canal seguro.', 'success');
      }
      await refreshOrganization();
    } catch (error) { setOrganizationFeedback(error.message, 'error'); }
  }

  async function updateOrganizationAnalyst(button) {
    try {
      const active = button.dataset.active !== 'true';
      const res = await authFetch(`/api/v1/organization/members/${encodeURIComponent(button.dataset.organizationMember)}`, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ active }) });
      if (!res.ok) throw new Error(await getApiError(res, 'No se pudo actualizar el Analyst.'));
      await refreshOrganization();
    } catch (error) { setOrganizationFeedback(error.message, 'error'); }
  }

  function openOrganizationPasswordReset(button) {
    // El modal accesible ofrece las dos opciones explícitas: generar o definir.
    openPasswordResetModal(
      button.dataset.organizationReset,
      button.dataset.organizationUsername,
      `/api/v1/organization/members/${encodeURIComponent(button.dataset.organizationReset)}`,
      'organization'
    );
  }

  async function saveOrganizationRepositoryAuthorization(event) {
    event.preventDefault();
    const userId = document.getElementById('organizationAuthorizationUserId').value;
    const repository = document.getElementById('organizationAuthorizationRepository').value.trim();
    if (!userId || !normalizeGithubRepository(repository)) { setOrganizationRepositoryFeedback('Selecciona un Analyst e ingresa un repositorio owner/repo válido.', 'error'); return; }
    try {
      const res = await authFetch('/api/v1/organization/repository-authorizations', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ user_id: userId, repository }) });
      if (!res.ok) throw new Error(await getApiError(res, 'No se pudo autorizar el repositorio.'));
      document.getElementById('organizationAuthorizationRepository').value = '';
      setOrganizationRepositoryFeedback('Repositorio autorizado.', 'success'); await refreshOrganization();
    } catch (error) { setOrganizationRepositoryFeedback(error.message, 'error'); }
  }

  async function updateOrganizationAuthorization(button) {
    try {
      const active = button.dataset.active !== 'true';
      const res = await authFetch(`/api/v1/organization/repository-authorizations/${encodeURIComponent(button.dataset.organizationAuthorization)}`, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ active }) });
      if (!res.ok) throw new Error(await getApiError(res, 'No se pudo actualizar la autorización.'));
      await refreshOrganization();
    } catch (error) { setOrganizationRepositoryFeedback(error.message, 'error'); }
  }

  // --- Consola de Administración ---
  function initAdminConsole() {
    document.querySelectorAll('#view-admin table').forEach(table => {
      const labelRows = () => {
        const headers = Array.from(table.querySelectorAll('thead th'), cell => cell.textContent.trim());
        table.querySelectorAll('tbody tr').forEach(row => row.querySelectorAll('td').forEach((cell, index) => {
          if (!cell.hasAttribute('colspan')) cell.dataset.label = headers[index] || '';
        }));
      };
      new MutationObserver(labelRows).observe(table.tBodies[0], { childList: true, subtree: true });
      labelRows();
    });
    function selectAdminSection(section) {
      document.querySelectorAll('#view-admin [data-admin-section]').forEach(element => {
        element.classList.toggle('admin-section-inactive', element.dataset.adminSection !== section);
      });
      document.querySelectorAll('[data-admin-target]').forEach(button => {
        button.setAttribute('aria-current', button.dataset.adminTarget === section ? 'page' : 'false');
      });
    }
    selectAdminSection('overview');
    document.querySelectorAll('[data-admin-target]').forEach(button => button.addEventListener('click', () => {
      if (!isPlatformAdmin()) return;
      selectAdminSection(button.dataset.adminTarget);
      switchView('admin', 'Consola de Administración');
      document.querySelector('.content-area')?.scrollTo({ top: 0 });
    }));
    const btnSimulate = document.getElementById('btnSimulateAudit');
    const createUserForm = document.getElementById('createUserForm');
    const btnRefreshUsers = document.getElementById('btnRefreshUsers');
    if (btnSimulate) {
      btnSimulate.addEventListener('click', () => {
        const dummy = {
          evaluation_id: 'sim-' + Math.random().toString(36).substring(2, 9),
          control_id: 'GH-001',
          rule: { id: 'GH-001-RULE', version: 1 },
          status: 'PASS',
          source: { type: 'GitHub', repository: 'example/controlled-repository', branch: 'main' },
          evidence: {
            required_review_approvals: 2,
            dismiss_stale_reviews: true,
            hash: 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855'
          },
          collected_at: new Date().toISOString(),
          evaluated_at: new Date().toISOString()
        };
        renderEvaluationResult(dummy);
        addHistoryEntry(dummy);
        alert('Simulación determinista ejecutada exitosamente.');
      });
    }
    if (btnRefreshUsers) btnRefreshUsers.addEventListener('click', refreshAdminUsers);
    document.getElementById('financeFilter')?.addEventListener('submit', event => { event.preventDefault(); refreshAdminFinance(); });
    document.getElementById('commercialSubscriptionForm')?.addEventListener('submit', registerCommercialSubscription);
    document.getElementById('btnExportFinance')?.addEventListener('click', () => {
      window.location.assign(`/api/v1/admin/finance/export?${financeParams()}`);
    });
    if (createUserForm) createUserForm.addEventListener('submit', createManagedUser);
    document.getElementById('repositoryAuthorizationForm')?.addEventListener('submit', saveRepositoryAuthorization);
    document.getElementById('passwordResetForm')?.addEventListener('submit', submitPasswordReset);
    document.getElementById('btnCancelPasswordReset')?.addEventListener('click', closePasswordResetModal);
    document.getElementById('passwordResetModal')?.addEventListener('keydown', (event) => {
      if (event.key === 'Escape') closePasswordResetModal();
    });
    document.querySelectorAll('input[name="resetPasswordStrategy"]').forEach(radio => {
      radio.addEventListener('change', updatePasswordResetVisibility);
    });
    document.getElementById('newUserPassword')?.addEventListener('input', () => updatePasswordFormState('newUserPassword', 'newUserPasswordConfirm', 'newUserPasswordPolicy', 'newUserPasswordMatch'));
    document.getElementById('newUserPasswordConfirm')?.addEventListener('input', () => updatePasswordFormState('newUserPassword', 'newUserPasswordConfirm', 'newUserPasswordPolicy', 'newUserPasswordMatch'));
    document.getElementById('resetUserPassword')?.addEventListener('input', () => updatePasswordFormState('resetUserPassword', 'resetUserPasswordConfirm', 'resetUserPasswordPolicy', 'resetUserPasswordMatch'));
    document.getElementById('resetUserPasswordConfirm')?.addEventListener('input', () => updatePasswordFormState('resetUserPassword', 'resetUserPasswordConfirm', 'resetUserPasswordPolicy', 'resetUserPasswordMatch'));
    document.getElementById('newUserRole')?.addEventListener('change', updateAdminRoleAcknowledgement);
    document.querySelectorAll('[data-password-toggle]').forEach(button => button.addEventListener('click', () => togglePasswordVisibility(button)));
    ['adminUserSearch', 'adminRoleFilter', 'adminStatusFilter'].forEach(id => {
      document.getElementById(id)?.addEventListener('input', renderAdminUsers);
      document.getElementById(id)?.addEventListener('change', renderAdminUsers);
    });
  }

  async function refreshAdminUsers() {
    const management = document.getElementById('adminUserManagement');
    const notice = document.getElementById('adminAccessNotice');
    const body = document.getElementById('adminUsersBody');
    if (!management || !notice || !body) return;
    if (!isPlatformAdmin()) {
      management.hidden = true;
      document.getElementById('adminAuditTrail').hidden = true;
      document.getElementById('adminFinancePanel').hidden = true;
      notice.hidden = false;
      return;
    }
    try {
      const res = await authFetch('/api/v1/admin/users', { headers: {} });
      if (!res.ok) throw new Error('No autorizado');
      state.adminUsers = await res.json();
      const ownerSelect = document.getElementById('commercialOwner');
      if (ownerSelect) {
        const selected = ownerSelect.value;
        ownerSelect.innerHTML = '<option value="">Selecciona propietario</option>' + state.adminUsers.filter(user => user.role === 'organization_owner' && user.active && !user.deleted_at).map(user => `<option value="${escapeHTML(user.id)}">${escapeHTML(user.username)}</option>`).join('');
        ownerSelect.value = selected;
      }
      renderAdminUsers();
      refreshUserAuditEvents();
      refreshAdminFinance();
      management.hidden = false;
      notice.hidden = true;
    } catch {
      management.hidden = true;
      document.getElementById('adminAuditTrail').hidden = true;
      notice.hidden = false;
      notice.textContent = 'No fue posible cargar la administración de usuarios.';
    }
  }

  async function refreshAdminFinance() {
    const panel = document.getElementById('adminFinancePanel');
    if (!panel || !isPlatformAdmin()) return;
    try {
      const res = await authFetch(`/api/v1/admin/finance?${financeParams()}`, { headers: {} });
      if (!res.ok) throw new Error('No autorizado');
      const data = await res.json();
      const plannedCommercial = (data.commercial_subscriptions || []).reduce((sum, row) => sum + Number(row.amount_clp || 0), 0);
      document.getElementById('financeNote').textContent = `${data.note} Los montos superiores son referenciales (pagos Sandbox de prueba y compromisos previstos); los costos de Google Cloud Billing no están conectados.`;
      const stateLabels = { active: 'Vigente', expired: 'Vencido', future: 'Futuro' };
      document.getElementById('financeSubscriptionsBody').innerHTML = (data.entitlement_summary || []).map(row => `<tr><td>${row.record_type === 'trial' ? 'Prueba' : 'Plan'}</td><td>${escapeHTML(row.plan_id === 'enterprise_trial' ? 'Enterprise Trial' : row.plan_id)}</td><td>${escapeHTML(stateLabels[row.status] || 'Desconocido')}</td><td>${Number(row.count)}</td><td>${row.billing_status === 'billable' ? 'Facturable' : 'No facturable'}</td></tr>`).join('') || '<tr><td colspan="5">No hay registros para este filtro.</td></tr>';
      const detailsBody = document.getElementById('financeDetailsBody');
      if (detailsBody) {
        detailsBody.innerHTML = (data.entitlement_details || []).map(row => `<tr><td>${escapeHTML(row.owner || '—')}</td><td>${row.record_type === 'trial' ? 'Prueba' : 'Plan'}</td><td>${escapeHTML(row.plan_id === 'enterprise_trial' ? 'Enterprise Trial' : planLabel(row.plan_id))}</td><td>${escapeHTML(stateLabels[row.status] || 'Desconocido')}</td><td>${row.billing_status === 'billable' ? 'Facturable' : 'No facturable'}</td><td>${row.recorded_at ? escapeHTML(formatSubscriptionDate(row.recorded_at)) : '—'}</td></tr>`).join('') || '<tr><td colspan="6">No hay cuentas o pruebas para este filtro.</td></tr>';
      }
      document.getElementById('commercialSubscriptionsBody').innerHTML = (data.commercial_subscriptions || []).map(row => `<tr><td>${escapeHTML(row.username)}</td><td>${escapeHTML(planLabel(row.plan_id))}</td><td>$${Number(row.amount_clp).toLocaleString('es-CL')} CLP</td><td>${escapeHTML(row.next_due_on)}</td><td>${escapeHTML(row.ends_on)}</td></tr>`).join('') || '<tr><td colspan="5">No hay compromisos comerciales para este filtro.</td></tr>';
      const txBody = document.getElementById('adminBillingTransactionsBody');
      let sandboxTotal = 0;
      if (txBody) {
        const txRes = await authFetch('/api/v1/admin/billing/transactions?limit=50', { headers: {} });
        const txs = txRes.ok ? await txRes.json() : [];
        sandboxTotal = txs.filter(tx => tx.status === 'APPLIED' && tx.is_sandbox).reduce((sum, tx) => sum + Number(tx.amount_clp || 0), 0);
        txBody.innerHTML = txs.map(tx => `<tr><td><code>${escapeHTML(tx.buy_order)}</code></td><td>${escapeHTML(planLabel(tx.from_plan_id))} → ${escapeHTML(planLabel(tx.to_plan_id))}</td><td>$${Number(tx.amount_clp).toLocaleString('es-CL')} ${escapeHTML(tx.currency)}</td><td><span class="banner-badge">${escapeHTML(tx.status)}</span></td><td>${tx.is_sandbox ? 'Sandbox (no facturable)' : 'Producción'}</td><td>${escapeHTML(formatSubscriptionDate(tx.created_at))}</td></tr>`).join('') || '<tr><td colspan="6">No hay transacciones de actualización registradas.</td></tr>';
      }
      document.getElementById('financeRevenue').textContent = `$${sandboxTotal.toLocaleString('es-CL')} CLP`;
      document.getElementById('financeCosts').textContent = `$${plannedCommercial.toLocaleString('es-CL')} CLP`;
      document.getElementById('financeProfit').textContent = `$${(sandboxTotal + plannedCommercial).toLocaleString('es-CL')} CLP`;
      panel.hidden = false;
    } catch {
      panel.hidden = true;
    }
  }

  async function registerCommercialSubscription(event) {
    event.preventDefault();
    const feedback = document.getElementById('commercialFeedback');
    const button = event.target.querySelector('button[type="submit"]');
    const data = { user_id: document.getElementById('commercialOwner').value, plan_id: document.getElementById('commercialPlan').value,
      amount_clp: Number(document.getElementById('commercialAmount').value), starts_on: document.getElementById('commercialStart').value,
      ends_on: document.getElementById('commercialEnd').value, next_due_on: document.getElementById('commercialDue').value };
    const ownerLabel = document.getElementById('commercialOwner').selectedOptions[0]?.textContent || '';
    if (!window.confirm(`Registrar el plan ${planLabel(data.plan_id)} para ${ownerLabel} por $${data.amount_clp.toLocaleString('es-CL')} CLP, con cobro previsto el ${data.next_due_on}? No se realizará ningún cargo automático.`)) return;
    button.disabled = true;
    feedback.textContent = 'Registrando…';
    try {
      const response = await authFetch('/api/v1/admin/commercial-subscriptions', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) });
      if (!response.ok) throw new Error(await getApiError(response, 'No se pudo registrar la suscripción.'));
      event.target.reset();
      feedback.textContent = 'Suscripción comercial registrada. No se realizó ningún cobro.';
      await refreshAdminFinance();
    } catch (error) {
      feedback.textContent = error.message;
    } finally { button.disabled = false; }
  }

  function financeParams() {
    const params = new URLSearchParams();
    const start = document.getElementById('financeStart')?.value;
    const end = document.getElementById('financeEnd')?.value;
    if (start) params.set('period_start', start);
    if (end) params.set('period_end', end);
    return params.toString();
  }

  function renderAdminUsers() {
    const body = document.getElementById('adminUsersBody');
    if (!body) return;
    const search = (document.getElementById('adminUserSearch')?.value || '').trim().toLowerCase();
    const role = document.getElementById('adminRoleFilter')?.value || '';
    const status = document.getElementById('adminStatusFilter')?.value || '';
    const users = state.adminUsers.filter(user =>
      (!search || user.username.toLowerCase().includes(search)) &&
      (!role || user.role === role) &&
      (status === 'archived' ? Boolean(user.deleted_at) : !user.deleted_at && (!status || (status === 'active') === Boolean(user.active)))
    );
    const count = document.getElementById('adminUserCount');
    if (count) count.textContent = `${users.length} de ${state.adminUsers.length} cuentas`;
    const activeUsers = state.adminUsers.filter(user => user.active && !user.deleted_at).length;
    const administrators = state.adminUsers.filter(user => user.role === 'platform_admin' && user.active).length;
    document.getElementById('adminTotalUsers').textContent = String(state.adminUsers.length);
    document.getElementById('adminActiveUsers').textContent = String(activeUsers);
    document.getElementById('adminAdminUsers').textContent = String(administrators);
    body.innerHTML = users.map(user => {
        const action = user.username === state.user.username
          ? '<span class="admin-helper">Cuenta actual</span>'
          : user.deleted_at ? `<button class="btn-copy" data-action="unarchive" data-user-id="${escapeHTML(user.id)}">Restaurar</button>` : `<div class="admin-action-group"><button class="btn-inline-danger" data-action="active" data-user-id="${escapeHTML(user.id)}" data-active="${user.active}">${user.active ? 'Desactivar' : 'Activar'}</button><button class="btn-copy" data-action="password" data-user-id="${escapeHTML(user.id)}">Restablecer</button>${user.role === 'organization_owner' ? '' : `<button class="btn-inline-danger" data-action="archive" data-user-id="${escapeHTML(user.id)}">Eliminar</button>`}</div>`;
        const activity = user.last_login_at || user.updated_at || user.created_at;
        const roleNames = {platform_admin: 'Platform Admin', organization_owner: 'Propietario', analyst: 'Analista'};
        return `<tr><td>${escapeHTML(user.username)}</td><td>${escapeHTML(roleNames[user.role] || user.role)}</td><td>${user.deleted_at ? 'Eliminado' : user.active ? 'Activo' : 'Desactivado'}</td><td>${activity ? new Date(activity).toLocaleString() : 'Sin registros'}</td><td>${action}</td></tr>`;
      }).join('') || '<tr><td colspan="5">No hay cuentas que coincidan con los filtros.</td></tr>';
    body.querySelectorAll('[data-user-id]').forEach(button => button.addEventListener('click', () => manageUserAction(button)));
  }

  function renderAuthorizationUserOptions() {
    const select = document.getElementById('authorizationUserId');
    if (!select) return;
    const current = select.value;
    const auditors = state.adminUsers.filter(user => user.role === 'auditor' && user.active);
    select.innerHTML = auditors.map(user => `<option value="${escapeHTML(user.id)}">${escapeHTML(user.username)}</option>`).join('') || '<option value="">No hay auditores activos</option>';
    if (auditors.some(user => user.id === current)) select.value = current;
  }

  async function loadRepositoryAuthorizations() {
    const body = document.getElementById('repositoryAuthorizationsBody');
    if (!body || !state.csrfToken || state.accessRole !== 'admin') return;
    try {
      const res = await authFetch('/api/v1/admin/repository-authorizations', { headers: {} });
      if (!res.ok) throw new Error('No se pudieron cargar las autorizaciones.');
      const authorizations = await res.json();
      body.innerHTML = authorizations.map(item => `<tr><td>${escapeHTML(item.username || item.user_id)}</td><td><code>${escapeHTML(item.repository)}</code></td><td>${item.active ? 'Activa' : 'Revocada'}</td><td><button type="button" class="btn-copy" data-repository-authorization-id="${escapeHTML(item.id)}" data-active="${item.active}">${item.active ? 'Revocar' : 'Reactivar'}</button></td></tr>`).join('') || '<tr><td colspan="4">Aún no hay repositorios autorizados.</td></tr>';
      body.querySelectorAll('[data-repository-authorization-id]').forEach(button => button.addEventListener('click', () => updateRepositoryAuthorization(button)));
    } catch (error) {
      setRepositoryAuthorizationFeedback(error.message, 'error');
    }
  }

  async function saveRepositoryAuthorization(event) {
    event.preventDefault();
    const userId = document.getElementById('authorizationUserId').value;
    const repository = document.getElementById('authorizationRepository').value.trim();
    if (!userId || !normalizeGithubRepository(repository)) {
      setRepositoryAuthorizationFeedback('Selecciona un auditor e ingresa un repositorio válido en formato owner/repo.', 'error');
      return;
    }
    try {
      const res = await authFetch('/api/v1/admin/repository-authorizations', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ user_id: userId, repository })
      });
      if (!res.ok) throw new Error(await getApiError(res, 'No se pudo autorizar el repositorio.'));
      document.getElementById('authorizationRepository').value = '';
      setRepositoryAuthorizationFeedback('Repositorio autorizado y registrado en la trazabilidad.', 'success');
      await loadRepositoryAuthorizations();
    } catch (error) { setRepositoryAuthorizationFeedback(error.message, 'error'); }
  }

  async function updateRepositoryAuthorization(button) {
    const active = button.dataset.active !== 'true';
    try {
      const res = await authFetch(`/api/v1/admin/repository-authorizations/${encodeURIComponent(button.dataset.repositoryAuthorizationId)}`, {
        method: 'PATCH', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ active })
      });
      if (!res.ok) throw new Error(await getApiError(res, 'No se pudo actualizar la autorización.'));
      setRepositoryAuthorizationFeedback(active ? 'Autorización reactivada.' : 'Autorización revocada.', 'success');
      await loadRepositoryAuthorizations();
    } catch (error) { setRepositoryAuthorizationFeedback(error.message, 'error'); }
  }

  function setRepositoryAuthorizationFeedback(message = '', tone = '') {
    const feedback = document.getElementById('repositoryAuthorizationFeedback');
    if (!feedback) return;
    feedback.textContent = message;
    feedback.dataset.tone = tone;
  }

  async function refreshUserAuditEvents() {
    const trail = document.getElementById('adminAuditTrail');
    const body = document.getElementById('adminAuditBody');
    if (!trail || !body || !isPlatformAdmin()) return;
    try {
      const res = await authFetch('/api/v1/admin/user-audit-events?limit=25', { headers: {} });
      if (!res.ok) throw new Error('No autorizado');
      const events = await res.json();
      const actionLabel = { account_created: 'Cuenta creada', account_updated: 'Cuenta actualizada' };
      body.innerHTML = events.map(event => `<tr><td>${new Date(event.created_at).toLocaleString()}</td><td>${actionLabel[event.action] || escapeHTML(event.action)}</td><td>${escapeHTML(event.actor_username || 'Sistema')}</td><td>${escapeHTML(event.target_username || '—')}</td><td>${escapeHTML(formatAuditDetails(event.details))}</td></tr>`).join('') || '<tr><td colspan="5">Aún no hay eventos administrativos.</td></tr>';
      trail.hidden = false;
    } catch {
      trail.hidden = true;
    }
  }

  function formatAuditDetails(details) {
    if (!details || typeof details !== 'object') return '—';
    if (details.password_reset) return 'Contraseña restablecida';
    return Object.entries(details).map(([key, value]) => `${key}: ${typeof value === 'object' ? `${value.from} → ${value.to}` : value}`).join(' · ') || '—';
  }

  async function createManagedUser(event) {
    event.preventDefault();
    const feedback = document.getElementById('adminUserFeedback');
    const button = document.getElementById('btnCreateUser');
    const payload = {
      username: document.getElementById('newUsername').value.trim(),
      password: document.getElementById('newUserPassword').value,
      role: document.getElementById('newUserRole').value
    };
    if (!validatePasswordForm('newUserPassword', 'newUserPasswordConfirm', 'newUserPasswordPolicy', 'newUserPasswordMatch')) {
      setAdminFeedback('Revisa los requisitos y confirma la contraseña temporal.', 'error');
      return;
    }
    if (payload.role === 'platform_admin' && !document.getElementById('newAdminAcknowledgementCheck').checked) {
      setAdminFeedback('Confirma explícitamente la asignación de privilegios administrativos.', 'error');
      return;
    }
    if (!document.getElementById('newUsername').checkValidity()) {
      setAdminFeedback('Ingresa un correo electrónico válido para la nueva cuenta.', 'error');
      document.getElementById('newUsername').focus();
      return;
    }
    if (button) button.disabled = true;
    setAdminFeedback('Creando cuenta y registrando la trazabilidad administrativa…');
    try {
      const res = await authFetch('/api/v1/admin/users', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload)
      });
      if (!res.ok) throw new Error(await getApiError(res, res.status === 409 ? 'El usuario ya existe.' : 'No se pudo crear el usuario.'));
      event.target.reset();
      updatePasswordFormState('newUserPassword', 'newUserPasswordConfirm', 'newUserPasswordPolicy', 'newUserPasswordMatch');
      updateAdminRoleAcknowledgement();
      setAdminFeedback('Cuenta creada correctamente. La contraseña temporal no se conserva en SecureCode.', 'success');
      await refreshAdminUsers();
    } catch (error) {
      setAdminFeedback(error.message, 'error');
    } finally {
      if (button) button.disabled = false;
    }
  }

  async function manageUserAction(button) {
    const action = button.dataset.action;
    const username = button.closest('tr')?.querySelector('td')?.textContent || 'este usuario';
    if (action === 'archive' || action === 'unarchive') {
      const message = action === 'archive' ? `¿Eliminar lógicamente a ${username}? Se revocará su acceso y se conservará la auditoría. Podrás restaurarlo.` : `¿Restaurar a ${username}? La cuenta quedará desactivada hasta que se active explícitamente.`;
      if (!window.confirm(message)) return;
      try {
        const response = await authFetch(`/api/v1/admin/users/${encodeURIComponent(button.dataset.userId)}/${action}`, { method: 'POST' });
        if (!response.ok) throw new Error(await getApiError(response, 'No se pudo actualizar la cuenta.'));
        await refreshAdminUsers();
        setAdminFeedback('Cuenta actualizada correctamente.', 'success');
      } catch (error) { setAdminFeedback(error.message, 'error'); }
      return;
    }
    if (action === 'active' && button.dataset.active === 'true' && !window.confirm(`¿Desactivar el acceso de ${username}? Podrás reactivarlo después.`)) return;
    if (action === 'role' && !window.confirm(`¿Cambiar el rol de ${username}? El nuevo permiso tendrá efecto en su próximo inicio de sesión.`)) return;
    const payload = action === 'active'
      ? { active: button.dataset.active !== 'true' }
      : null;
    if (action === 'password') {
      openPasswordResetModal(button.dataset.userId, username);
      return;
    }
    try {
      const res = await authFetch(`/api/v1/admin/users/${encodeURIComponent(button.dataset.userId)}`, {
        method: 'PATCH', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
      if (!res.ok) throw new Error(await getApiError(res, 'No se pudo actualizar el usuario.'));
      await refreshAdminUsers();
      setAdminFeedback(`Cuenta ${action === 'active' ? 'actualizada' : 'con rol actualizado'} correctamente.`, 'success');
    } catch (error) { setAdminFeedback(error.message, 'error'); }
  }

  function passwordRules(value) {
    return {
      length: value.length >= 12,
      lower: /[a-z]/.test(value),
      upper: /[A-Z]/.test(value),
      number: /\d/.test(value),
      symbol: /[^A-Za-z0-9]/.test(value)
    };
  }

  function updatePasswordFormState(passwordId, confirmationId, policyId, matchId) {
    const password = document.getElementById(passwordId)?.value || '';
    const confirmation = document.getElementById(confirmationId)?.value || '';
    const rules = passwordRules(password);
    document.getElementById(policyId)?.querySelectorAll('[data-rule]').forEach(item => {
      const valid = rules[item.dataset.rule];
      item.dataset.valid = String(valid);
      item.textContent = `${valid ? '✓' : '○'} ${item.textContent.replace(/^[✓○]\s*/, '')}`;
    });
    const match = document.getElementById(matchId);
    if (match) {
      match.textContent = !confirmation ? '' : password === confirmation ? 'Las contraseñas coinciden.' : 'Las contraseñas no coinciden.';
      match.dataset.tone = password === confirmation ? 'success' : 'error';
    }
  }

  function validatePasswordForm(passwordId, confirmationId, policyId, matchId) {
    updatePasswordFormState(passwordId, confirmationId, policyId, matchId);
    const password = document.getElementById(passwordId)?.value || '';
    const confirmation = document.getElementById(confirmationId)?.value || '';
    return Object.values(passwordRules(password)).every(Boolean) && password === confirmation;
  }

  function updateAdminRoleAcknowledgement() {
    const isAdmin = document.getElementById('newUserRole')?.value === 'platform_admin';
    const acknowledgement = document.getElementById('newAdminAcknowledgement');
    const checkbox = document.getElementById('newAdminAcknowledgementCheck');
    if (acknowledgement) acknowledgement.hidden = !isAdmin;
    if (!isAdmin && checkbox) checkbox.checked = false;
  }

  function togglePasswordVisibility(button) {
    const input = document.getElementById(button.dataset.passwordToggle);
    if (!input) return;
    const visible = input.type === 'text';
    input.type = visible ? 'password' : 'text';
    button.textContent = visible ? 'Mostrar' : 'Ocultar';
    button.setAttribute('aria-label', visible ? 'Mostrar contraseña' : 'Ocultar contraseña');
  }

  function setAdminFeedback(message = '', tone = '') {
    const feedback = document.getElementById('adminUserFeedback');
    if (!feedback) return;
    feedback.textContent = message;
    feedback.dataset.tone = tone;
  }

  function updatePasswordResetVisibility() {
    const scope = state.passwordResetTarget?.scope;
    const strategyGroup = document.getElementById('passwordResetStrategyGroup');
    const fieldGroup = document.getElementById('passwordResetPasswordFieldGroup');
    const note = document.getElementById('passwordResetGenerateNote');
    if (strategyGroup) strategyGroup.hidden = scope !== 'organization';
    const generate = scope === 'organization'
      && document.querySelector('input[name="resetPasswordStrategy"]:checked')?.value === 'generate';
    if (fieldGroup) fieldGroup.hidden = generate;
    if (note) note.hidden = !generate;
  }

  function openPasswordResetModal(userId, username, endpoint = null, scope = 'platform') {
    state.passwordResetTarget = { userId, username, endpoint, scope };
    const modal = document.getElementById('passwordResetModal');
    document.getElementById('passwordResetDescription').textContent = scope === 'organization'
      ? `Restablece la contraseña de ${username}. Genera una temporal segura o defínela tú.`
      : `Define una nueva contraseña temporal para ${username}. No será mostrada nuevamente.`;
    document.getElementById('passwordResetForm').reset();
    document.getElementById('passwordResetFeedback').textContent = '';
    if (scope === 'organization') {
      const generateRadio = document.getElementById('resetStrategyGenerate');
      if (generateRadio) generateRadio.checked = true;
    }
    updatePasswordResetVisibility();
    updatePasswordFormState('resetUserPassword', 'resetUserPasswordConfirm', 'resetUserPasswordPolicy', 'resetUserPasswordMatch');
    modal?.classList.add('active');
    modal?.setAttribute('aria-hidden', 'false');
    const firstFocus = scope === 'organization' ? document.getElementById('resetStrategyGenerate') : document.getElementById('resetUserPassword');
    firstFocus?.focus();
  }

  function closePasswordResetModal() {
    const modal = document.getElementById('passwordResetModal');
    modal?.classList.remove('active');
    modal?.setAttribute('aria-hidden', 'true');
    state.passwordResetTarget = null;
  }

  async function submitPasswordReset(event) {
    event.preventDefault();
    const feedback = document.getElementById('passwordResetFeedback');
    const button = document.getElementById('btnConfirmPasswordReset');
    const target = state.passwordResetTarget;
    if (!target) return;
    // En modo generado el backend crea la contraseña: no se valida el campo.
    const generateTemp = target.scope === 'organization'
      && document.querySelector('input[name="resetPasswordStrategy"]:checked')?.value === 'generate';
    if (!generateTemp && !validatePasswordForm('resetUserPassword', 'resetUserPasswordConfirm', 'resetUserPasswordPolicy', 'resetUserPasswordMatch')) {
      if (feedback) feedback.textContent = 'Revisa los requisitos y confirma la contraseña.';
      return;
    }
    if (button) button.disabled = true;
    if (feedback) feedback.textContent = 'Restableciendo contraseña…';
    try {
      const endpoint = target.endpoint || `/api/v1/admin/users/${encodeURIComponent(target.userId)}`;
      const payload = generateTemp
        ? { generate_temp: true }
        : { password: document.getElementById('resetUserPassword').value };
      const res = await authFetch(endpoint, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
      if (!res.ok) throw new Error(await getApiError(res, 'No se pudo restablecer la contraseña.'));
      const data = await res.json();
      const tempPassword = target.scope === 'organization' ? data.temporary_password : null;
      closePasswordResetModal();
      if (target.scope === 'organization') {
        if (tempPassword) openOrganizationPasswordPanel(target.username, tempPassword);
        setOrganizationFeedback(`Contraseña restablecida para ${target.username}.`, 'success');
        await refreshOrganization();
      } else {
        setAdminFeedback(`Contraseña restablecida para ${target.username}.`, 'success');
        await refreshAdminUsers();
      }
    } catch (error) {
      if (feedback) feedback.textContent = error.message;
    } finally {
      if (button) button.disabled = false;
    }
  }

  async function getApiError(response, fallback) {
    try {
      const data = await response.json();
      return data.detail || fallback;
    } catch {
      return fallback;
    }
  }

  function updateAdminHealthCard() {
    const lat = document.getElementById('adminLatencyVal');
    const dbStat = document.getElementById('adminDbStatusVal');
    if (lat && state.systemHealth.latencyMs !== null) {
      lat.textContent = `${state.systemHealth.latencyMs} ms`;
    }
    if (dbStat) {
      dbStat.textContent = state.systemHealth.status === 'online' ? 'PostgreSQL 15 Conectado' : 'Desconectado';
    }
  }

  // --- Modal de Autenticación / Login ---
  function initAuthModal() {
    const modal = document.getElementById('authModal');
    const form = document.getElementById('loginForm');
    const btnClearSession = document.getElementById('btnClearSession');
    const btnLogout = document.getElementById('btnLogout');
    const btnCloseModal = document.getElementById('btnCloseAuthModal');
    const btnOpenLogin = document.getElementById('btnOpenLogin');
    const registrationForm = document.getElementById('registrationForm');

    if (btnOpenLogin) {
      btnOpenLogin.addEventListener('click', () => openAuthModal());
    }

    if (btnCloseModal) {
      btnCloseModal.addEventListener('click', () => closeAuthModal());
    }
    document.getElementById('btnShowRegistration')?.addEventListener('click', showRegistrationForm);
    document.getElementById('btnShowLogin')?.addEventListener('click', showLoginForm);
    document.getElementById('btnShowRecovery')?.addEventListener('click', showRecoveryForm);
    document.getElementById('btnShowLoginFromRecovery')?.addEventListener('click', showLoginForm);
    document.getElementById('btnCloseRegistrationModal')?.addEventListener('click', closeAuthModal);
    document.getElementById('btnCloseRecoveryModal')?.addEventListener('click', closeAuthModal);

    btnClearSession?.addEventListener('click', clearAuthenticatedSession);
    btnLogout?.addEventListener('click', clearAuthenticatedSession);

    if (form) {
      form.addEventListener('submit', async (e) => {
        e.preventDefault();
        const user = document.getElementById('authUsername').value.trim();
        const pass = document.getElementById('authPassword').value;
        removeAuthAlert();

        const formData = new URLSearchParams();
        formData.append('username', user);
        formData.append('password', pass);

        try {
          const res = await fetch('/api/v1/auth/session', {
            method: 'POST',
            headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
            body: formData,
            credentials: 'same-origin'
          });

          if (!res.ok) {
            showAuthError(res.status === 401
              ? 'Usuario o contraseña incorrectos. Verifique sus credenciales.'
              : 'No fue posible iniciar sesión. Inténtelo nuevamente.');
            return;
          }

          const data = await res.json();
          state.csrfToken = data.csrf_token;
          state.user.username = data.username;
          const roleNames={platform_admin:'Platform Admin',organization_owner:'Organization Owner',organization_admin:'Organization Admin',analyst:'Analyst',viewer:'Viewer'}; state.user.role = roleNames[data.role] || data.role;
          localStorage.setItem('securecode_user', JSON.stringify(state.user));
          updateUserBadge();
          closeAuthModal();
          await syncAuthenticatedUser();
        } catch (error) {
          showAuthError('Error al comunicarse con el servicio de autenticación.');
        }
      });
    }

    registrationForm?.addEventListener('submit', async event => {
      event.preventDefault();
      removeAuthAlert();
      const acceptance = document.getElementById('registrationAcceptance');
      try {
        const packageResponse = await fetch('/api/v1/service-documents/current');
        if (!packageResponse.ok) throw new Error('No fue posible verificar los documentos vigentes.');
        const serviceDocumentPackage = await packageResponse.json();
        const payload = {
          organization_name: document.getElementById('registrationOrganizationName').value.trim(),
          username: document.getElementById('registrationUsername').value.trim(),
          password: document.getElementById('registrationPassword').value,
          password_confirmation: document.getElementById('registrationPasswordConfirmation').value,
          accepted_document_package_id: serviceDocumentPackage.package_id,
          accepted_document_package_version: serviceDocumentPackage.version,
          accepted_document_package_sha256: serviceDocumentPackage.sha256,
          acceptance_confirmed: Boolean(acceptance?.checked)
        };
        if (!Object.values(passwordRules(payload.password)).every(Boolean) || payload.password !== payload.password_confirmation) {
          showAuthError('Revisa la contraseña y su confirmación.'); return;
        }
        if (!payload.acceptance_confirmed) {
          showAuthError('Debe aceptar las condiciones del servicio y el alcance técnico.'); return;
        }
        const res = await fetch('/api/v1/auth/register', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
        if (!res.ok) throw new Error(await getApiError(res, 'No se pudo crear la organización.'));
        const data = await res.json();
        registrationForm.reset(); showLoginForm();
        showAuthSuccess(data.verification_required
          ? 'Organización creada. Revisa tu correo y confirma la cuenta antes de iniciar sesión.'
          : 'Organización creada. Ahora inicia sesión con la cuenta propietaria.');
      } catch (error) { showAuthError(error.message); }
    });

    document.getElementById('recoveryForm')?.addEventListener('submit', async event => {
      event.preventDefault();
      removeAuthAlert();
      const username = document.getElementById('recoveryUsername').value.trim();
      try {
        const res = await fetch('/api/v1/auth/password-recovery', {
          method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ username })
        });
        if (!res.ok) throw new Error(await getApiError(res, 'No fue posible procesar la solicitud.'));
        document.getElementById('recoveryForm').reset(); showLoginForm();
        showAuthSuccess('Si existe una cuenta activa para ese correo, recibirás instrucciones para restablecer la contraseña.');
      } catch (error) { showAuthError(error.message); }
    });

    document.getElementById('btnCancelPublicPasswordReset')?.addEventListener('click', closePublicPasswordReset);
    document.getElementById('publicPasswordResetForm')?.addEventListener('submit', submitPublicPasswordReset);

    updateUserBadge();
  }

  // La identidad presentada en la UI procede del servidor, no de datos editables del navegador.
  async function syncAuthenticatedUser() {
    try {
      const res = await authFetch('/api/v1/auth/me');
      if (!res.ok) throw new Error('Sesión expirada');
      const profile = await res.json();
      state.csrfToken = readCsrfCookie();
      state.user.username = profile.username;
      const roleNames={platform_admin:'Platform Admin',organization_owner:'Organization Owner',organization_admin:'Organization Admin',analyst:'Analyst',viewer:'Viewer'}; state.user.role = roleNames[profile.role] || profile.role;
      state.accessRole = profile.role;
      localStorage.setItem('securecode_user', JSON.stringify(state.user));
      updateUserBadge();
      updateAdminAccess();
      updateHistoryAccess();
      updateEvaluatorAccess();
      loadPersistentHistory();
      refreshAdminUsers();
      refreshOrganization();
      loadClientSettings();
      loadSubscription();
      loadEnterpriseTrial();
      loadFinOps();
      loadManagementReport();
    } catch {
      clearAuthenticatedSession();
    }
  }

  function openAuthModal() {
    const modal = document.getElementById('authModal');
    removeAuthAlert();
    showLoginForm();
    if (modal) modal.classList.add('active');
  }

  function closeAuthModal() {
    const modal = document.getElementById('authModal');
    removeAuthAlert();
    if (modal) modal.classList.remove('active');
  }

  function showAuthError(message) {
    const form = ['recoveryForm', 'registrationForm', 'loginForm']
      .map((id) => document.getElementById(id))
      .find((candidate) => candidate && !candidate.hidden);
    if (!form) return;
    removeAuthAlert();
    const alert = document.createElement('div');
    alert.id = 'authErrorAlert';
    alert.className = 'auth-error-alert';
    alert.setAttribute('role', 'alert');
    alert.textContent = message;
    form.before(alert);
  }

  function showAuthSuccess(message) {
    const form = document.getElementById('loginForm');
    if (!form) return;
    removeAuthAlert();
    const alert = document.createElement('div');
    alert.id = 'authErrorAlert'; alert.className = 'auth-success-alert'; alert.setAttribute('role', 'status'); alert.textContent = message;
    form.before(alert);
  }

  function showRegistrationForm() {
    removeAuthAlert();
    document.getElementById('loginForm').hidden = true;
    document.getElementById('registrationForm').hidden = false;
    document.getElementById('authModalTitle').textContent = 'Crear organización';
    document.getElementById('authAccountNote').textContent = 'Crearás la primera cuenta Organization Owner. Después podrás crear Analyst desde Mi Organización.';
    document.getElementById('registrationOrganizationName')?.focus();
  }

  function showRecoveryForm() {
    removeAuthAlert();
    document.getElementById('loginForm').hidden = true;
    document.getElementById('registrationForm').hidden = true;
    document.getElementById('recoveryForm').hidden = false;
    document.getElementById('authModalTitle').textContent = 'Recuperar contraseña';
    document.getElementById('authAccountNote').textContent = 'Te enviaremos un enlace de un solo uso si existe una cuenta activa para el correo indicado.';
    document.getElementById('recoveryUsername')?.focus();
  }

  function showLoginForm() {
    document.getElementById('registrationForm').hidden = true;
    document.getElementById('recoveryForm').hidden = true;
    document.getElementById('loginForm').hidden = false;
    document.getElementById('authModalTitle').textContent = 'Iniciar Sesión';
    document.getElementById('authAccountNote').textContent = 'Si tu organización aún no usa SecureCode, crea la cuenta propietaria. Los Analyst son creados por su propietario.';
  }

  async function handleAccountActionLink() {
    const params = new URLSearchParams(window.location.hash.slice(1));
    const verificationToken = params.get('verify_email');
    const recoveryToken = params.get('reset_password');
    if (!verificationToken && !recoveryToken) return;
    // Do not retain a one-time token in browser history, copied URLs or logs.
    history.replaceState(null, '', `${window.location.pathname}${window.location.search}`);
    if (verificationToken) {
      try {
        const res = await fetch('/api/v1/auth/email-verification/confirm', {
          method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ token: verificationToken })
        });
        if (!res.ok) throw new Error(await getApiError(res, 'No fue posible confirmar el correo.'));
        openAuthModal();
        showAuthSuccess('Correo confirmado. Ya puedes iniciar sesión.');
      } catch (error) { openAuthModal(); showAuthError(error.message); }
      return;
    }
    state.publicRecoveryToken = recoveryToken;
    document.getElementById('publicPasswordResetModal')?.classList.add('active');
    document.getElementById('publicResetPassword')?.focus();
  }

  function closePublicPasswordReset() {
    state.publicRecoveryToken = null;
    document.getElementById('publicPasswordResetForm')?.reset();
    document.getElementById('publicPasswordResetFeedback').textContent = '';
    document.getElementById('publicPasswordResetModal')?.classList.remove('active');
  }

  async function submitPublicPasswordReset(event) {
    event.preventDefault();
    const feedback = document.getElementById('publicPasswordResetFeedback');
    const password = document.getElementById('publicResetPassword').value;
    const confirmation = document.getElementById('publicResetPasswordConfirmation').value;
    if (!state.publicRecoveryToken) { feedback.textContent = 'El enlace de recuperación ya no está disponible. Solicita uno nuevo.'; return; }
    if (!Object.values(passwordRules(password)).every(Boolean) || password !== confirmation) {
      feedback.textContent = 'Revisa la contraseña y su confirmación.'; return;
    }
    try {
      const res = await fetch('/api/v1/auth/password-recovery/confirm', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ token: state.publicRecoveryToken, password, password_confirmation: confirmation })
      });
      if (!res.ok) throw new Error(await getApiError(res, 'No fue posible actualizar la contraseña.'));
      closePublicPasswordReset(); openAuthModal();
      showAuthSuccess('Contraseña actualizada. Ya puedes iniciar sesión.');
    } catch (error) { feedback.textContent = error.message; }
  }

  function removeAuthAlert() {
    document.getElementById('authErrorAlert')?.remove();
  }

  function updateUserBadge() {
    const nameEl = document.getElementById('userProfileName');
    const roleEl = document.getElementById('userProfileRole');
    const avatarEl = document.getElementById('userAvatarInitial');

    const signedIn = Boolean(state.csrfToken && state.accessRole);
    if (nameEl) nameEl.textContent = signedIn ? state.user.username : 'Iniciar sesión';
    if (roleEl) roleEl.textContent = signedIn ? state.user.role : 'Acceso seguro requerido';
    if (avatarEl) avatarEl.textContent = signedIn ? state.user.username.charAt(0).toUpperCase() : '?';
    const logoutButton = document.getElementById('btnLogout');
    if (logoutButton) logoutButton.hidden = !signedIn;
  }

  function resetVisitorEvaluationState() {
    // Signing out must not leave account-scoped input, error text, or evidence
    // from the previous person visible to the next visitor on this device.
    const form = document.getElementById('evaluatorForm');
    form?.reset();
    const repoInput = document.getElementById('repoInput');
    const branchInput = document.getElementById('branchInput');
    if (repoInput) repoInput.value = '';
    if (branchInput) branchInput.value = 'main';
    state.selectedControl = 'GH-001';
    renderControlSelector();
    setEvaluatorFeedback();
    document.getElementById('resultContainer')?.classList.remove('active');
    document.getElementById('resRepository').textContent = 'Aún no se ha realizado una evaluación';
    document.getElementById('resEvaluationId').textContent = '—';
    document.getElementById('resultHashText').textContent = '—';
    document.getElementById('jsonPayloadBody').textContent = 'La evidencia estructurada aparecerá aquí después de una evaluación.';
    document.getElementById('btnDownloadEvaluationJson').hidden = true;
  }

  function clearAuthenticatedSession() {
    if (state.csrfToken) void revokeServerSession();
    clearLocalSession();
  }

  function clearLocalSession() {
    state.csrfToken = null;
    state.accessRole = null;
    state.evalHistory = [];
    state.adminUsers = [];
    state.finops = null;
    state.managementReport = null;
    state.subscriptionData = null;
    state.enterpriseTrial = null;
    state.organizationMembers = [];
    state.organizationAuthorizations = [];
    state.organizationAnalystEntitlements = null;
    localStorage.removeItem('securecode_user');
    localStorage.removeItem('securecode_history');
    state.user = { username: 'Iniciar sesión', role: 'Acceso seguro requerido' };
    resetVisitorEvaluationState();
    updateUserBadge();
    updateAdminAccess();
    updateHistoryAccess();
    updateEvaluatorAccess();
    updateSettingsAccess();
    updateSubscriptionAccess();
    updateFinOpsAccess();
    updateManagementReportAccess();
    refreshOrganization();
    refreshAdminUsers();
  }

})();
