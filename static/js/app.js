/* 国际物流CRM · app.js
 * Login, application shell, hash router and session lifecycle.
 */
(function () {
  'use strict';
  const CRM = window.CRM;
  const ui = CRM.ui;
  const api = CRM.api;

  const NAV = [
    { key: 'dashboard', label: '工作台', icon: 'dashboard', href: '#/dashboard', group: '业务工作台' },
    { key: 'customers', label: '客户管理', icon: 'customers', href: '#/customers', group: '业务工作台' },
    { key: 'followups', label: '跟进任务', icon: 'followup', href: '#/followups', group: '业务工作台' },
    { key: 'reports', label: '数据报表', icon: 'chart', href: '#/reports', group: '数据分析' },
    { key: 'accounts', label: '账号管理', icon: 'shield', href: '#/accounts', group: '系统管理', adminOnly: true },
    { key: 'settings', label: '系统设置', icon: 'settings', href: '#/settings', group: '系统管理' }
  ];

  const ROUTES = [
    { name: 'dashboard', re: /^\/dashboard$/, page: 'dashboard', nav: 'dashboard', title: '工作台' },
    { name: 'customers', re: /^\/customers$/, page: 'customers', nav: 'customers', title: '客户管理' },
    { name: 'customer-detail', re: /^\/customers\/(\d+)$/, page: 'customers', nav: 'customers', title: '客户详情' },
    { name: 'followups', re: /^\/followups$/, page: 'followups', nav: 'followups', title: '跟进记录' },
    { name: 'tasks', re: /^\/tasks$/, page: 'tasks', nav: 'followups', title: '任务管理' },
    { name: 'accounts', re: /^\/accounts$/, page: 'accounts', nav: 'accounts', title: '账号管理', adminOnly: true },
    { name: 'reports', re: /^\/reports$/, page: 'reports', nav: 'reports', title: '数据报表' },
    { name: 'settings', re: /^\/settings$/, page: 'settings', nav: 'settings', title: '系统设置' }
  ];

  function isAdmin() {
    return !!(CRM.store.user && CRM.store.user.role === 'admin');
  }
  function can(flag) {
    const perms = (CRM.store.meta && CRM.store.meta.permissions) || {};
    return perms[flag] !== false;
  }

  const app = document.getElementById('app');
  let currentRoute = null;
  let demoAccounts = [];

  CRM.app = {};
  // 页面模块统一通过这两个帮助函数判定账号类型与能力标记（模块内不要直接读 role 字符串）。
  CRM.isAdmin = isAdmin;
  CRM.can = can;

  function demoAccountsHtml() {
    if (!demoAccounts.length) return '';
    return `<div class="login-demo">
      <div class="login-demo-title"><span>演示账号</span><em>点击自动填充</em></div>
      <div class="login-demo-list">${demoAccounts.map((a) => `<button type="button" data-demo-user="${ui.escapeAttr(a.username)}" data-demo-pass="${ui.escapeAttr(a.password)}"><strong>${ui.esc(a.role)}</strong><small>${ui.esc(a.username)}</small></button>`).join('')}</div>
    </div>`;
  }

  async function loadPublicConfig() {
    try {
      const cfg = await api.get('/api/public-config');
      demoAccounts = Array.isArray(cfg.demo_accounts) ? cfg.demo_accounts : [];
    } catch (e) {
      demoAccounts = [];
    }
  }

  function navigate(path, replace) {
    CRM.router.go(path, replace);
  }
  CRM.navigate = navigate;

  function matchRoute(path) {
    if (path === '/team') path = '/accounts';
    for (const r of ROUTES) {
      const m = path.match(r.re);
      if (m) {
        const params = {};
        if (r.name === 'customer-detail') params.id = m[1];
        return { ...r, params, path };
      }
    }
    return null;
  }

  /* ------------------------------------------------------------------ */
  /* Login                                                              */
  /* ------------------------------------------------------------------ */
  function showLogin(message) {
    CRM.store.user = null;
    document.body.classList.remove('app-ready');
    document.body.classList.remove('modal-open');
    document.body.classList.remove('sidebar-open');
    const modalRoot = document.getElementById('modal-root');
    if (modalRoot) modalRoot.innerHTML = '';
    document.title = '登录 · 国际物流CRM';
    app.innerHTML = `
      <div class="login-page">
        <section class="login-brand">
          <div class="login-brand-inner">
            <div class="login-lockup">
              <span class="brand-mark brand-mark-lg">${ui.icon('globe', 24)}</span>
              <div><div class="brand-name">国际物流CRM</div><div class="brand-sub">客户开发与团队管理</div></div>
            </div>
            <div class="login-hero">
              <span class="login-kicker">INTERNATIONAL LOGISTICS · CUSTOMER DEVELOPMENT</span>
              <h1>让每一个国际物流客户<br>都被跟到底、看得清</h1>
              <p>客户画像、开发与合作记录、阶段推进与团队业绩报表，一套系统管好国际物流客户开发的全部过程。</p>
            </div>
            <div class="login-points">
              <div class="login-point"><span>${ui.icon('target', 20)}</span><div><strong>客户全生命周期</strong><small>未合作跟开发、已合作跟经营，10 个阶段推进，记录永久留痕</small></div></div>
              <div class="login-point"><span>${ui.icon('globe', 20)}</span><div><strong>两套客户画像</strong><small>直客看货、同行看线路与资源，还能自己添加描述项</small></div></div>
              <div class="login-point"><span>${ui.icon('shield', 20)}</span><div><strong>两类账号，权限隔离</strong><small>业务账户只看本人客户，管理员统管全部客户与账号</small></div></div>
            </div>
            <div class="login-route-art" aria-hidden="true">
              <svg viewBox="0 0 560 240" preserveAspectRatio="none">
                <defs>
                  <linearGradient id="routeGrad" x1="0" y1="0" x2="1" y2="1">
                    <stop offset="0" stop-color="#60a5fa" stop-opacity=".05"/>
                    <stop offset=".5" stop-color="#60a5fa" stop-opacity=".55"/>
                    <stop offset="1" stop-color="#34d399" stop-opacity=".1"/>
                  </linearGradient>
                </defs>
                <path d="M20 210 C 160 40, 300 200, 540 50" fill="none" stroke="url(#routeGrad)" stroke-width="1.5" stroke-dasharray="5 7"/>
                <path d="M20 180 C 170 250, 330 130, 540 120" fill="none" stroke="url(#routeGrad)" stroke-width="1.2" stroke-dasharray="4 8"/>
                <circle cx="20" cy="210" r="4" fill="#60a5fa"/><circle cx="540" cy="50" r="4" fill="#34d399"/>
                <circle cx="540" cy="120" r="3" fill="#93c5fd"/>
              </svg>
              <span class="route-city city-la">Los Angeles</span>
              <span class="route-city city-ny">New York</span>
              <span class="route-city city-sh">Shanghai</span>
            </div>
            <div class="login-brand-foot">© ${new Date().getFullYear()} 国际物流CRM · 数据存储于企业服务器</div>
          </div>
        </section>
        <section class="login-panel">
          <div class="login-card">
            <div class="login-card-head">
              <span class="brand-mark">${ui.icon('globe', 22)}</span>
              <span class="login-card-brand">国际物流CRM</span>
            </div>
            <h2>登录工作台</h2>
            <p class="login-desc">使用企业分配的账号登录：管理员管理全部客户与账号，业务账户只处理本人负责的客户。</p>
            <form id="login-form" class="login-form" autocomplete="on">
              <div class="login-error" id="login-error">${message ? ui.esc(message) : ''}</div>
              <label class="login-field">
                <span>登录账号</span>
                <div class="login-input">${ui.icon('user', 18)}<input name="username" id="login-username" type="text" placeholder="请输入登录账号" autocomplete="username" required></div>
              </label>
              <label class="login-field">
                <span>登录密码</span>
                <div class="login-input">${ui.icon('lock', 18)}<input name="password" id="login-password" type="password" placeholder="请输入登录密码" autocomplete="current-password" required><button type="button" class="pw-toggle" id="pw-toggle" aria-label="显示密码">${ui.icon('eye', 17)}</button></div>
              </label>
              <button class="btn btn-primary login-submit" type="submit" id="login-submit">${ui.icon('arrowRight', 18)}<span>登录系统</span></button>
            </form>
            ${demoAccountsHtml()}
            <div class="login-hint">${ui.icon('shield', 15)} 权限由后端校验 · 登录状态加密保存于 HttpOnly Cookie</div>
          </div>
          <div class="login-panel-foot">首次部署请阅读 README 并修改演示账号密码</div>
        </section>
      </div>`;

    const form = document.getElementById('login-form');
    const errorEl = document.getElementById('login-error');
    const submit = document.getElementById('login-submit');
    document.getElementById('pw-toggle').addEventListener('click', () => {
      const pw = document.getElementById('login-password');
      const isPw = pw.type === 'password';
      pw.type = isPw ? 'text' : 'password';
      document.getElementById('pw-toggle').innerHTML = ui.icon(isPw ? 'eyeOff' : 'eye', 17);
    });
    document.querySelectorAll('[data-demo-user]').forEach((btn) => {
      btn.addEventListener('click', () => {
        document.getElementById('login-username').value = btn.dataset.demoUser;
        document.getElementById('login-password').value = btn.dataset.demoPass;
        errorEl.textContent = '';
        document.getElementById('login-password').focus();
      });
    });
    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      errorEl.textContent = '';
      const data = ui.formToObject(form);
      if (!data.username || !data.password) {
        errorEl.textContent = '请输入账号和密码';
        return;
      }
      submit.disabled = true;
      submit.innerHTML = `<span class="btn-spinner"></span><span>正在登录…</span>`;
      try {
        const res = await api.post('/api/auth/login', data);
        CRM.store.user = res.user;
        const meta = await api.get('/api/meta');
        CRM.store.meta = meta;
        CRM.store.today = meta.today;
        await enterApp();
      } catch (err) {
        errorEl.textContent = err.message || '登录失败';
        submit.disabled = false;
        submit.innerHTML = `${ui.icon('arrowRight', 18)}<span>登录系统</span>`;
      }
    });
  }

  /* ------------------------------------------------------------------ */
  /* Shell                                                              */
  /* ------------------------------------------------------------------ */
  function navHtml() {
    let lastGroup = '';
    return NAV.filter((item) => !item.adminOnly || isAdmin()).map((item) => {
      let html = '';
      if (item.group !== lastGroup) {
        html += `<div class="nav-section-label">${ui.esc(item.group)}</div>`;
        lastGroup = item.group;
      }
      html += `<a class="nav-item" href="${item.href}" data-nav="${item.key}">
        <span class="nav-icon">${ui.icon(item.icon, 19)}</span>
        <span class="nav-text">${ui.esc(item.label)}</span>
        <span class="nav-active-bar"></span>
      </a>`;
      return html;
    }).join('');
  }

  function formatTopbarDate() {
    const d = ui.parseDate(CRM.store.today || new Date()) || new Date();
    const weekday = ['周日', '周一', '周二', '周三', '周四', '周五', '周六'][d.getDay()];
    return `${d.getFullYear()}年${d.getMonth() + 1}月${d.getDate()}日 ${weekday}`;
  }

  function shellHtml() {
    const user = CRM.store.user;
    const meta = CRM.store.meta || {};
    const roleLabel = user.role_label || CRM.constants.ROLE_LABELS[user.role] || user.role;
    return `
      <div class="app-shell">
        <div class="sidebar-overlay" id="sidebar-overlay"></div>
        <aside class="sidebar" id="sidebar">
          <div class="sidebar-brand">
            <a class="sidebar-logo" href="#/dashboard">
              <span class="brand-mark">${ui.icon('globe', 22)}</span>
              <span class="sidebar-brand-text"><strong>国际物流CRM</strong><small>客户开发 · 团队管理</small></span>
            </a>
            <button class="sidebar-close icon-btn" id="sidebar-close" aria-label="关闭菜单">${ui.icon('x', 18)}</button>
          </div>
          <nav class="nav-menu" aria-label="主导航">${navHtml()}</nav>
          <div class="sidebar-footer">
            <button class="sidebar-user" id="sidebar-user" type="button">
              ${ui.avatar(user.name, 36)}
              <span class="sidebar-user-main"><strong>${ui.esc(user.name)}</strong><small>${ui.esc(roleLabel)}${user.team_name ? ' · ' + ui.esc(user.team_name) : ''}</small></span>
              ${ui.icon('chevronRight', 15)}
            </button>
            <div class="sidebar-version">v${ui.esc(meta.version || '1.0.0')} · 数据实时保存</div>
          </div>
        </aside>
        <main class="main-area">
          <header class="topbar">
            <div class="topbar-left">
              <button class="icon-btn menu-toggle" id="menu-toggle" aria-label="打开菜单">${ui.icon('menu', 20)}</button>
              <div class="topbar-heading">
                <div class="breadcrumb">国际物流CRM <span>/</span> <b id="topbar-section">工作台</b></div>
                <div class="topbar-title" id="topbar-title">工作台</div>
              </div>
            </div>
            <div class="topbar-right">
              <div class="topbar-date">${ui.icon('calendar', 15)}<span>${formatTopbarDate()}</span></div>
              <button class="icon-btn topbar-bell" id="topbar-tasks" title="今日待办与逾期任务" aria-label="任务提醒">
                ${ui.icon('bell', 20)}<span class="topbar-badge" id="topbar-task-badge" style="display:none">0</span>
              </button>
              <div class="topbar-divider"></div>
              ${can('can_create_customer') ? `<button class="quick-add btn btn-primary btn-sm" id="quick-add-customer">${ui.icon('plus', 16)}<span>新建客户</span></button>` : ''}
              <div class="topbar-user-wrap">
                <button class="topbar-user" id="user-menu-btn" type="button">
                  ${ui.avatar(user.name, 34)}
                  <span class="topbar-user-text"><strong>${ui.esc(user.name)}</strong><small>${ui.esc(roleLabel)}</small></span>
                  ${ui.icon('chevronDown', 14)}
                </button>
                <div class="user-popover" id="user-popover">
                  <div class="user-popover-head">${ui.avatar(user.name, 40)}<div><strong>${ui.esc(user.name)}</strong><small>${ui.esc(user.username)} · ${ui.esc(roleLabel)}</small></div></div>
                  <div class="user-popover-meta">${ui.icon('team', 14)} ${ui.esc(user.team_name || '未加入团队')}</div>
                  <button type="button" class="popover-item" id="menu-change-password">${ui.icon('key', 16)} 修改密码</button>
                  <button type="button" class="popover-item" id="menu-settings">${ui.icon('settings', 16)} 个人与系统设置</button>
                  <div class="popover-sep"></div>
                  <button type="button" class="popover-item danger" id="menu-logout">${ui.icon('logout', 16)} 退出登录</button>
                </div>
              </div>
            </div>
          </header>
          <div class="content"><div id="page-view" class="page-view"></div></div>
        </main>
      </div>`;
  }

  async function enterApp() {
    if (!CRM.store.meta) {
      CRM.store.meta = await api.get('/api/meta');
      CRM.store.today = CRM.store.meta.today;
    }
    document.body.classList.add('app-ready');
    app.innerHTML = shellHtml();
    bindShell();
    await refreshTaskBadge();
    if (!window.location.hash || window.location.hash === '#/login') {
      navigate('/dashboard', true);
    } else {
      renderCurrent();
    }
  }

  async function refreshTaskBadge() {
    try {
      const data = await api.get('/api/tasks', { view: 'today', page_size: 1 });
      const summary = data.summary || {};
      const n = (Number(summary.today) || 0) + (Number(summary.overdue) || 0);
      CRM.setTaskBadge(n);
    } catch (e) {
      try {
        const data = await api.get('/api/dashboard');
        CRM.setTaskBadge((data.task_summary.today || 0) + (data.task_summary.overdue || 0));
      } catch (ignored) { /* the badge is non-critical */ }
    }
  }
  CRM.app.refreshTaskBadge = refreshTaskBadge;

  function bindShell() {
    const sidebar = document.getElementById('sidebar');
    const overlay = document.getElementById('sidebar-overlay');
    const openSidebar = () => { sidebar.classList.add('mobile-open'); overlay.classList.add('show'); document.body.classList.add('sidebar-open'); };
    const closeSidebar = () => { sidebar.classList.remove('mobile-open'); overlay.classList.remove('show'); document.body.classList.remove('sidebar-open'); };
    document.getElementById('menu-toggle').addEventListener('click', openSidebar);
    document.getElementById('sidebar-close').addEventListener('click', closeSidebar);
    overlay.addEventListener('click', closeSidebar);
    document.querySelectorAll('.nav-item').forEach((a) => a.addEventListener('click', () => { if (window.innerWidth <= 900) closeSidebar(); }));
    document.getElementById('topbar-tasks').addEventListener('click', () => navigate('/tasks'));
    const quickAdd = document.getElementById('quick-add-customer');
    if (quickAdd) quickAdd.addEventListener('click', () => navigate('/customers?new=1'));
    document.getElementById('sidebar-user').addEventListener('click', () => navigate('/settings'));

    const userBtn = document.getElementById('user-menu-btn');
    const popover = document.getElementById('user-popover');
    userBtn.addEventListener('click', (e) => { e.stopPropagation(); popover.classList.toggle('show'); });
    document.addEventListener('click', (e) => {
      if (popover.classList.contains('show') && !popover.contains(e.target) && !userBtn.contains(e.target)) popover.classList.remove('show');
    });
    document.getElementById('menu-change-password').addEventListener('click', () => { popover.classList.remove('show'); openPasswordModal(); });
    document.getElementById('menu-settings').addEventListener('click', () => { popover.classList.remove('show'); navigate('/settings'); });
    document.getElementById('menu-logout').addEventListener('click', async () => {
      popover.classList.remove('show');
      try { await api.post('/api/auth/logout'); } catch (e) {}
      CRM.store.user = null;
      showLogin('已安全退出');
    });
    window.addEventListener('resize', () => { if (window.innerWidth > 900) closeSidebar(); });
  }

  function updateNav(route) {
    document.querySelectorAll('.nav-item').forEach((a) => a.classList.toggle('active', a.dataset.nav === route.nav));
    const section = document.getElementById('topbar-section');
    if (section) section.textContent = route.title;
    CRM.setPageTitle(route.title, '');
    document.title = `${route.title} · 国际物流CRM`;
  }

  function errorView(container, err, retry) {
    container.innerHTML = `<div class="page-error">
      <div class="page-error-icon">${ui.icon('alertCircle', 32)}</div>
      <h2>页面加载失败</h2>
      <p>${ui.esc((err && err.message) || '未知错误')}</p>
      <button class="btn btn-primary" id="page-retry">重新加载</button>
    </div>`;
    const btn = container.querySelector('#page-retry');
    if (btn) btn.addEventListener('click', retry || renderCurrent);
  }

  function renderCurrent() {
    if (!CRM.store.user) { showLogin(); return; }
    const parsed = CRM.router.parse();
    const path = parsed.path || '/dashboard';
    const route = matchRoute(path);
    const view = document.getElementById('page-view');
    if (!view) return;
    if (!route) {
      CRM.setPageTitle('页面不存在');
      view.innerHTML = ui.emptyState({
        icon: 'inbox', title: '页面不存在', description: '请从左侧菜单选择功能',
        actionHtml: '<a class="btn btn-primary" href="#/dashboard">返回工作台</a>'
      });
      return;
    }
    if (route.adminOnly && !isAdmin()) {
      ui.toast('账号管理仅管理员可用', 'warning');
      navigate('/dashboard', true);
      return;
    }
    route.query = parsed.query;
    currentRoute = route;
    CRM.router.current = route;
    updateNav(route);
    const page = CRM.pages[route.page];
    if (!page || typeof page.render !== 'function') {
      view.innerHTML = ui.emptyState({
        icon: 'layers', title: '页面模块正在加载', description: `未找到「${route.title}」页面模块，请刷新后重试。`
      });
      return;
    }
    view.innerHTML = `<div class="page-loading"><span class="spinner"></span><span>正在加载数据…</span></div>`;
    try {
      const result = page.render(view, route);
      if (result && typeof result.catch === 'function') {
        result.catch((err) => errorView(view, err, () => renderCurrent()));
      }
    } catch (err) {
      errorView(view, err, () => renderCurrent());
    }
    if (page.title && !route.params.id) CRM.setPageTitle(page.title, page.subtitle || '');
  }
  CRM.app.renderCurrent = renderCurrent;

  /* ------------------------------------------------------------------ */
  /* Password modal                                                     */
  /* ------------------------------------------------------------------ */
  function openPasswordModal() {
    const m = ui.modal({
      title: '修改登录密码',
      subtitle: '密码至少 8 位，建议包含字母与数字',
      size: 'sm',
      body: `<form id="password-form" class="form-grid">
        <div class="form-field full"><label class="form-label">原密码 <span class="req">*</span></label><input class="input" type="password" name="old_password" required autocomplete="current-password"></div>
        <div class="form-field full"><label class="form-label">新密码 <span class="req">*</span></label><input class="input" type="password" name="new_password" required minlength="8" autocomplete="new-password"></div>
        <div class="form-field full"><label class="form-label">确认新密码 <span class="req">*</span></label><input class="input" type="password" name="confirm_password" required minlength="8" autocomplete="new-password"></div>
      </form>`,
      footer: `<button class="btn btn-secondary" data-cancel>取消</button><button class="btn btn-primary" id="save-password">保存新密码</button>`,
      onMount: (el, close) => {
        el.querySelector('[data-cancel]').addEventListener('click', close);
        el.querySelector('#save-password').addEventListener('click', async () => {
          const form = el.querySelector('#password-form');
          const data = ui.formToObject(form);
          if (!data.old_password || !data.new_password) { ui.fieldError(form, '请填写原密码和新密码'); return; }
          if (data.new_password.length < 8) { ui.fieldError(form, '新密码至少 8 个字符'); return; }
          if (data.new_password !== data.confirm_password) { ui.fieldError(form, '两次输入的新密码不一致'); return; }
          const btn = el.querySelector('#save-password');
          btn.disabled = true;
          try {
            await api.post('/api/auth/password', { old_password: data.old_password, new_password: data.new_password });
            ui.toast('密码已更新，其他设备需要重新登录', 'success');
            close();
          } catch (err) {
            ui.fieldError(form, err.message || '修改失败');
            btn.disabled = false;
          }
        });
      }
    });
    return m;
  }
  CRM.app.openPasswordModal = openPasswordModal;

  /* ------------------------------------------------------------------ */
  /* Boot                                                               */
  /* ------------------------------------------------------------------ */
  async function boot() {
    document.body.classList.remove('app-ready');
    app.innerHTML = `<div class="boot-screen"><div class="boot-logo">${ui.icon('globe', 28)}</div><div class="boot-name">国际物流CRM</div><span class="spinner"></span></div>`;
    try {
      const me = await api.get('/api/auth/me');
      CRM.store.user = me.user;
      CRM.store.meta = await api.get('/api/meta');
      CRM.store.today = CRM.store.meta.today;
      await enterApp();
    } catch (err) {
      if (err && err.status === 401) {
        await loadPublicConfig();
        showLogin();
      } else {
        app.innerHTML = `<div class="boot-screen"><div class="boot-error">${ui.icon('alertCircle', 30)}<h2>无法连接服务</h2><p>${ui.esc(err.message || '请检查服务是否启动')}</p><button class="btn btn-primary" id="boot-retry">重新连接</button></div></div>`;
        document.getElementById('boot-retry').addEventListener('click', () => location.reload());
      }
    }
  }

  window.addEventListener('hashchange', () => {
    if (!CRM.store.user) {
      const path = CRM.router.parse().path;
      if (path !== '/login') showLogin();
      return;
    }
    renderCurrent();
  });

  window.addEventListener('crm:unauthorized', () => {
    if (CRM.store.user) {
      CRM.store.user = null;
      showLogin('登录状态已失效，请重新登录');
    }
  });

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }
})();
