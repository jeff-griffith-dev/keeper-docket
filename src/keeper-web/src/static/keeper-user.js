/**
 * Shared dev identity switcher & Docket priority helpers for keeper-web (INT-002).
 *
 * - Stores active dev user ID in localStorage (`keeper.activeUserId`)
 * - Automatically attaches `X-Dev-User-Id` on all `/api/*` and `/keeper/*` fetches
 * - Renders an inline user switcher in `.topbar-right` backed by `GET /api/users`
 * - Provides Docket's true priority scale: 1 (Critical) .. 5 (Minimal)
 */
(function () {
  const STORAGE_KEY = 'keeper.activeUserId';
  const STUB_USER_ID = '00000000-0000-0000-0000-000000000001';

  function getActiveUserId() {
    return localStorage.getItem(STORAGE_KEY) || STUB_USER_ID;
  }

  function setActiveUserId(userId) {
    if (!userId) return;
    localStorage.setItem(STORAGE_KEY, userId);
    window.location.reload();
  }

  // Intercept /api/* and /keeper/* fetch calls to attach X-Dev-User-Id
  const nativeFetch = window.fetch.bind(window);
  window.fetch = function (input, init) {
    const url = typeof input === 'string' ? input : (input && input.url) || '';
    if (url.startsWith('/api/') || url.startsWith('/keeper/')) {
      const nextInit = Object.assign({}, init || {});
      const headers = new Headers(
        nextInit.headers || (typeof input !== 'string' && input && input.headers) || undefined
      );
      if (!headers.has('X-Dev-User-Id')) {
        headers.set('X-Dev-User-Id', getActiveUserId());
      }
      nextInit.headers = headers;
      return nativeFetch(input, nextInit);
    }
    return nativeFetch(input, init);
  };

  function injectSharedStyles() {
    if (document.getElementById('keeper-user-shared-styles')) return;
    const style = document.createElement('style');
    style.id = 'keeper-user-shared-styles';
    style.textContent = `
      .topbar-user-wrap {
        display: flex;
        align-items: center;
        gap: 8px;
      }
      .topbar-user-label {
        font-family: var(--font-mono, monospace);
        font-size: 10px;
        text-transform: uppercase;
        letter-spacing: 0.08em;
        color: var(--text-muted, #555a66);
      }
      .topbar-user-select {
        background: var(--bg-raised, #1e2127);
        color: var(--text-primary, #e8eaed);
        border: 1px solid var(--border-light, #343840);
        border-radius: 4px;
        padding: 3px 8px;
        font-family: var(--font-sans, sans-serif);
        font-size: 12px;
        cursor: pointer;
        max-width: 190px;
      }
      .topbar-user-select:hover,
      .topbar-user-select:focus {
        border-color: var(--accent, #4a9eff);
        outline: none;
      }
      .pri-1 { background: #2a1010; color: #e05252; border: 1px solid #3a1515; }
      .pri-2 { background: #1f1810; color: #e09052; border: 1px solid #2e2210; }
      .pri-3 { background: #161d29; color: #7bb4ff; border: 1px solid #223047; }
      .pri-4 { background: #1e2127; color: #b0b7c3; border: 1px solid #2a2d35; }
      .pri-5 { background: #16181c; color: #8f97a4; border: 1px solid #2a2d35; }

      /* ── Shared Mobile Drawer & Responsive Shell (<= 768px) ── */
      .mobile-menu-btn {
        display: none;
        align-items: center;
        justify-content: center;
        width: 32px;
        height: 32px;
        border-radius: 4px;
        border: 1px solid var(--border, #2a2d35);
        background: var(--bg-raised, #1e2127);
        color: var(--text-primary, #edf0f4);
        font-size: 16px;
        line-height: 1;
        cursor: pointer;
        flex-shrink: 0;
      }
      .mobile-menu-btn:hover,
      .mobile-menu-btn:focus-visible {
        border-color: var(--accent, #4a9eff);
        color: var(--accent, #4a9eff);
        outline: none;
      }
      .mobile-nav-backdrop {
        display: none;
        position: fixed;
        inset: 0;
        background: rgba(0, 0, 0, 0.58);
        z-index: 940;
      }
      body.nav-open .mobile-nav-backdrop {
        display: block;
      }

      /* ── Shared In-Page Dialog Modal ── */
      .ku-modal-backdrop {
        position: fixed;
        inset: 0;
        background: rgba(0, 0, 0, 0.65);
        display: flex;
        align-items: center;
        justify-content: center;
        z-index: 1200;
        padding: 12px;
      }
      .ku-modal {
        background: var(--bg-surface, #16181c);
        border: 1px solid var(--border-light, #343840);
        border-radius: 8px;
        width: 420px;
        max-width: 100%;
        box-shadow: 0 16px 40px rgba(0, 0, 0, 0.6);
        overflow: hidden;
        color: var(--text-primary, #edf0f4);
        font-family: var(--font-sans, sans-serif);
      }
      .ku-modal-header {
        padding: 12px 16px;
        border-bottom: 1px solid var(--border, #2a2d35);
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 10px;
      }
      .ku-modal-title {
        font-size: 14px;
        font-weight: 600;
      }
      .ku-modal-close {
        padding: 2px 8px;
        border-radius: 4px;
        border: 1px solid var(--border, #2a2d35);
        color: var(--text-secondary, #b0b7c3);
        background: var(--bg-raised, #1e2127);
        font-size: 12px;
        cursor: pointer;
      }
      .ku-modal-close:hover { color: var(--text-primary, #edf0f4); border-color: var(--border-light, #343840); }
      .ku-modal-body {
        padding: 16px;
        display: flex;
        flex-direction: column;
        gap: 12px;
      }
      .ku-modal-msg {
        font-size: 13px;
        color: var(--text-secondary, #b0b7c3);
        line-height: 1.5;
        white-space: pre-line;
      }
      .ku-modal-field {
        display: flex;
        flex-direction: column;
        gap: 5px;
      }
      .ku-modal-field label {
        font-family: var(--font-mono, monospace);
        font-size: 11px;
        color: var(--text-secondary, #b0b7c3);
      }
      .ku-modal-field input,
      .ku-modal-field textarea,
      .ku-modal-field select {
        background: var(--bg, #0e0f11);
        border: 1px solid var(--border-light, #343840);
        border-radius: 4px;
        padding: 7px 10px;
        font-size: 13px;
        font-family: inherit;
        color: var(--text-primary, #edf0f4);
        width: 100%;
      }
      .ku-modal-field input:focus,
      .ku-modal-field textarea:focus,
      .ku-modal-field select:focus {
        outline: none;
        border-color: var(--accent, #4a9eff);
      }
      .ku-modal-err {
        padding: 8px 10px;
        border-radius: 4px;
        background: var(--overdue-bg, #1f1214);
        border: 1px solid var(--overdue, #e05252);
        color: #f6b3b3;
        font-size: 12px;
        white-space: pre-line;
        display: none;
      }
      .ku-modal-err.visible { display: block; }
      .ku-modal-footer {
        padding: 12px 16px;
        border-top: 1px solid var(--border, #2a2d35);
        display: flex;
        justify-content: flex-end;
        gap: 8px;
      }
      .ku-btn {
        padding: 6px 14px;
        border-radius: 4px;
        font-size: 12px;
        font-weight: 500;
        cursor: pointer;
        border: 1px solid var(--border, #2a2d35);
        background: var(--bg-raised, #1e2127);
        color: var(--text-secondary, #b0b7c3);
      }
      .ku-btn:hover { background: var(--bg-hover, #252830); color: var(--text-primary, #edf0f4); }
      .ku-btn-primary { background: var(--accent, #4a9eff); border-color: var(--accent, #4a9eff); color: #08121f; }
      .ku-btn-primary:hover { filter: brightness(1.08); color: #08121f; background: var(--accent, #4a9eff); }
      .ku-btn-success { background: var(--on-track, #52a882); border-color: var(--on-track, #52a882); color: #071710; }
      .ku-btn-success:hover { filter: brightness(1.08); color: #071710; background: var(--on-track, #52a882); }
      .ku-btn-danger { background: var(--overdue-bg, #1f1214); border-color: var(--overdue, #e05252); color: var(--overdue, #e05252); }
      .ku-btn-danger:hover { background: #331618; color: #ff8080; }
      .ku-btn:disabled { opacity: 0.45; cursor: not-allowed; }

      @media (max-width: 900px) {
        html, body {
          max-width: 100%;
          overflow-x: clip;
        }
        .shell {
          grid-template-columns: minmax(0, 1fr) !important;
          grid-template-rows: auto 1fr !important;
          width: 100%;
          max-width: 100%;
        }
        .main {
          min-width: 0 !important;
          max-width: 100% !important;
        }
        .mobile-menu-btn {
          display: inline-flex;
        }
        .topbar {
          flex-wrap: wrap !important;
          height: auto !important;
          min-height: 48px;
          min-width: 0 !important;
          width: 100%;
          max-width: 100% !important;
          padding: 8px 12px !important;
          gap: 6px 10px !important;
        }
        .topbar-sep,
        .topbar-context {
          display: none !important;
        }
        .topbar-logo {
          font-size: 12px !important;
          white-space: nowrap;
        }
        .topbar-right {
          gap: 6px !important;
          min-width: 0;
        }
        .topbar-user-wrap {
          gap: 4px;
          min-width: 0;
        }
        .topbar-user-label {
          display: none;
        }
        .topbar-user-select {
          max-width: 128px;
          font-size: 11px;
          padding: 3px 6px;
        }
        .topbar-avatar {
          width: 24px !important;
          height: 24px !important;
          font-size: 10px !important;
          flex-shrink: 0;
        }
        .topbar-breadcrumb {
          order: 3;
          flex-basis: 100%;
          flex-wrap: nowrap;
          overflow: hidden;
          white-space: nowrap;
          font-size: 11px !important;
          padding-top: 6px;
          border-top: 1px solid var(--border, #2a2d35);
          min-width: 0;
        }
        .topbar-breadcrumb .bc-link,
        .topbar-breadcrumb .bc-current {
          overflow: hidden;
          text-overflow: ellipsis;
          white-space: nowrap;
          min-width: 0;
        }
        .sidebar {
          position: fixed !important;
          top: 0;
          left: 0;
          bottom: 0;
          width: 250px !important;
          max-width: 82vw;
          z-index: 950;
          transform: translateX(-105%);
          transition: transform 0.2s ease;
          box-shadow: 8px 0 28px rgba(0, 0, 0, 0.6);
          overflow-y: auto;
        }
        body.nav-open .sidebar {
          transform: translateX(0);
        }
      }
    `;
    document.head.appendChild(style);
  }

  function initMobileNav() {
    if (document.getElementById('mobile-menu-btn')) return;
    const topbar = document.querySelector('.topbar');
    const sidebar = document.querySelector('.sidebar');
    if (!topbar || !sidebar) return;

    const btn = document.createElement('button');
    btn.id = 'mobile-menu-btn';
    btn.type = 'button';
    btn.className = 'mobile-menu-btn';
    btn.setAttribute('aria-label', 'Toggle navigation');
    btn.setAttribute('aria-expanded', 'false');
    btn.textContent = '☰';
    topbar.insertBefore(btn, topbar.firstChild);

    const backdrop = document.createElement('div');
    backdrop.className = 'mobile-nav-backdrop';
    backdrop.id = 'mobile-nav-backdrop';
    document.body.appendChild(backdrop);

    function setOpen(open) {
      document.body.classList.toggle('nav-open', open);
      btn.setAttribute('aria-expanded', open ? 'true' : 'false');
      btn.textContent = open ? '✕' : '☰';
    }

    btn.addEventListener('click', (e) => {
      e.stopPropagation();
      setOpen(!document.body.classList.contains('nav-open'));
    });
    backdrop.addEventListener('click', () => setOpen(false));
    sidebar.addEventListener('click', (e) => {
      if (e.target.closest('.nav-item')) setOpen(false);
    });
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && document.body.classList.contains('nav-open')) {
        setOpen(false);
        btn.focus();
      }
    });
  }

  function initials(name) {
    return String(name || '?')
      .trim()
      .split(/\s+/)
      .map(w => w[0] || '')
      .join('')
      .toUpperCase()
      .slice(0, 2) || '?';
  }

  function priorityMeta(p) {
    const n = Number(p);
    switch (n) {
      case 1: return { code: 'CRIT', label: '1 · Critical', cls: 'pri-1' };
      case 2: return { code: 'HIGH', label: '2 · High',     cls: 'pri-2' };
      case 3: return { code: 'MED',  label: '3 · Medium',   cls: 'pri-3' };
      case 4: return { code: 'LOW',  label: '4 · Low',      cls: 'pri-4' };
      case 5: return { code: 'MIN',  label: '5 · Minimal',  cls: 'pri-5' };
      default: return { code: 'MED', label: '3 · Medium',   cls: 'pri-3' };
    }
  }

  async function initTopbar() {
    injectSharedStyles();
    initMobileNav();
    const activeId = getActiveUserId();
    let users = [];
    try {
      const r = await nativeFetch('/api/users');
      if (r.ok) users = await r.json();
    } catch {
      // leave empty; fallback below
    }

    const usersMap = Object.fromEntries(users.map(u => [u.id, u.displayName]));
    let activeUser = users.find(u => u.id === activeId);

    // If stored user no longer exists in DB (e.g., fresh DB), fall back cleanly
    if (!activeUser && users.length > 0) {
      activeUser = users.find(u => u.id === STUB_USER_ID) || users[0];
      localStorage.setItem(STORAGE_KEY, activeUser.id);
    }

    const displayName = activeUser ? activeUser.displayName : 'Dev User';
    const userSpan = document.getElementById('topbar-user');
    const avatarEl = document.getElementById('topbar-avatar');
    const statusEl = document.getElementById('sidebar-status');

    if (avatarEl) {
      avatarEl.textContent = initials(displayName);
    }

    if (userSpan && users.length > 0) {
      const wrap = document.createElement('div');
      wrap.className = 'topbar-user-wrap';

      const lbl = document.createElement('span');
      lbl.className = 'topbar-user-label';
      lbl.textContent = 'as';

      const sel = document.createElement('select');
      sel.id = 'topbar-user-select';
      sel.className = 'topbar-user-select';
      sel.title = 'Switch active dev user (X-Dev-User-Id)';

      for (const u of users) {
        const opt = document.createElement('option');
        opt.value = u.id;
        opt.textContent = u.displayName;
        if (activeUser && u.id === activeUser.id) opt.selected = true;
        sel.appendChild(opt);
      }

      sel.addEventListener('change', () => setActiveUserId(sel.value));
      wrap.appendChild(lbl);
      wrap.appendChild(sel);
      userSpan.replaceWith(wrap);
    } else if (userSpan) {
      userSpan.textContent = displayName;
    }

    if (statusEl) {
      statusEl.innerHTML = users.length > 0
        ? 'keeper v0.2.0<br>docket api · connected'
        : 'keeper v0.2.0<br><span style="color:var(--overdue)">docket api · offline</span>';
    }

    return {
      user: activeUser || { id: activeId, displayName, email: null },
      users,
      usersMap,
    };
  }

  function openDialog(opts) {
    injectSharedStyles();
    const existing = document.getElementById('ku-modal-backdrop');
    if (existing) existing.remove();

    const prevFocus = document.activeElement;
    const {
      title = 'Confirm',
      message = '',
      fields = [],
      submitLabel = 'Confirm',
      cancelLabel = 'Cancel',
      variant = 'primary', // primary | success | danger
      onSubmit,
    } = opts || {};

    const backdrop = document.createElement('div');
    backdrop.id = 'ku-modal-backdrop';
    backdrop.className = 'ku-modal-backdrop';

    const modal = document.createElement('div');
    modal.className = 'ku-modal';
    modal.setAttribute('role', 'dialog');
    modal.setAttribute('aria-modal', 'true');
    modal.setAttribute('aria-labelledby', 'ku-dlg-title');

    const header = document.createElement('div');
    header.className = 'ku-modal-header';
    const titleEl = document.createElement('span');
    titleEl.id = 'ku-dlg-title';
    titleEl.className = 'ku-modal-title';
    titleEl.textContent = title;
    const closeBtn = document.createElement('button');
    closeBtn.type = 'button';
    closeBtn.className = 'ku-modal-close';
    closeBtn.setAttribute('aria-label', 'Close dialog');
    closeBtn.textContent = '✕';
    header.append(titleEl, closeBtn);

    const form = document.createElement('form');
    const body = document.createElement('div');
    body.className = 'ku-modal-body';

    if (message) {
      const msgEl = document.createElement('div');
      msgEl.className = 'ku-modal-msg';
      msgEl.textContent = message;
      body.appendChild(msgEl);
    }

    const inputs = {};
    let firstInput = null;

    for (const f of fields) {
      const wrap = document.createElement('div');
      wrap.className = 'ku-modal-field';
      const id = `ku-field-${f.name}`;
      const lbl = document.createElement('label');
      lbl.htmlFor = id;
      lbl.textContent = f.label;
      wrap.appendChild(lbl);

      let ctrl;
      if (f.type === 'textarea') {
        ctrl = document.createElement('textarea');
        ctrl.rows = f.rows || 3;
      } else if (f.type === 'select') {
        ctrl = document.createElement('select');
        for (const opt of (f.options || [])) {
          const o = document.createElement('option');
          o.value = opt.value;
          o.textContent = opt.label;
          if (opt.value === f.value) o.selected = true;
          ctrl.appendChild(o);
        }
      } else {
        ctrl = document.createElement('input');
        ctrl.type = f.type || 'text';
      }
      ctrl.id = id;
      ctrl.name = f.name;
      if (f.type !== 'select' && f.value != null) ctrl.value = f.value;
      if (f.placeholder) ctrl.placeholder = f.placeholder;
      if (f.required) ctrl.required = true;
      if (f.min) ctrl.min = f.min;

      wrap.appendChild(ctrl);
      body.appendChild(wrap);
      inputs[f.name] = ctrl;
      if (!firstInput) firstInput = ctrl;
    }

    const errEl = document.createElement('div');
    errEl.className = 'ku-modal-err';
    errEl.setAttribute('role', 'alert');
    body.appendChild(errEl);

    const footer = document.createElement('div');
    footer.className = 'ku-modal-footer';
    const cancelBtn = document.createElement('button');
    cancelBtn.type = 'button';
    cancelBtn.className = 'ku-btn';
    cancelBtn.textContent = cancelLabel;
    const submitBtn = document.createElement('button');
    submitBtn.type = 'submit';
    submitBtn.className = `ku-btn ku-btn-${variant}`;
    submitBtn.textContent = submitLabel;
    footer.append(cancelBtn, submitBtn);

    form.append(body, footer);
    modal.append(header, form);
    backdrop.appendChild(modal);
    document.body.appendChild(backdrop);

    let busy = false;
    function close() {
      document.removeEventListener('keydown', onKey);
      backdrop.remove();
      if (prevFocus && typeof prevFocus.focus === 'function' && document.contains(prevFocus)) {
        prevFocus.focus();
      }
    }
    function showErr(msg) {
      errEl.textContent = msg;
      errEl.classList.add('visible');
    }
    function onKey(e) {
      if (e.key === 'Escape' && !busy) { e.preventDefault(); close(); }
    }

    document.addEventListener('keydown', onKey);
    closeBtn.addEventListener('click', () => { if (!busy) close(); });
    cancelBtn.addEventListener('click', () => { if (!busy) close(); });
    backdrop.addEventListener('click', (e) => { if (e.target === backdrop && !busy) close(); });

    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      if (busy) return;
      errEl.classList.remove('visible');
      const values = {};
      for (const f of fields) {
        const val = inputs[f.name].value;
        values[f.name] = typeof val === 'string' ? val.trim() : val;
        if (f.required && !values[f.name]) {
          showErr(`${f.label} is required.`);
          inputs[f.name].focus();
          return;
        }
      }
      if (!onSubmit) { close(); return; }
      busy = true;
      submitBtn.disabled = true;
      try {
        const keepOpen = await onSubmit(values, showErr);
        if (keepOpen !== true) close();
      } catch (err) {
        showErr(err && err.message ? err.message : String(err));
      } finally {
        busy = false;
        if (document.contains(submitBtn)) submitBtn.disabled = false;
      }
    });

    (firstInput || submitBtn).focus();
  }

  window.KeeperUser = {
    STUB_USER_ID,
    getId: getActiveUserId,
    setId: setActiveUserId,
    initTopbar,
    openDialog,
    priorityMeta,
    initials,
  };
})();
