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
    `;
    document.head.appendChild(style);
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

  window.KeeperUser = {
    STUB_USER_ID,
    getId: getActiveUserId,
    setId: setActiveUserId,
    initTopbar,
    priorityMeta,
    initials,
  };
})();
