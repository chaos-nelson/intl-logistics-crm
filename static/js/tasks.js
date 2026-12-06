/* ==========================================================================
 * 任务管理页  #/tasks   —   FE3（跟进 / 任务前端）
 * 依赖：CRM.api / CRM.ui / CRM.store（契约见 docs/FRONTEND.md）
 * 职责：今日待办 / 未来任务 / 已逾期 / 已完成 / 已取消 五视图，统计卡、搜索、
 *       负责人筛选、新建 / 编辑 / 完成 / 重新打开 / 取消 / 删除任务、关联客户选择。
 * ========================================================================== */
(function () {
  'use strict';

  var CRM = window.CRM;
  if (!CRM) { return; }

  var BASE_ICONS = window.fe3Icons || {};

  /* 本页额外需要的图标（与 followups.js 的本地图标合并，不依赖 core 图标名） */
  var EXTRA_ICONS = {
    check: '<polyline points="20 6 9 17 4 12"/>',
    clipboard: '<path d="M9 2h6a1 1 0 0 1 1 1v2H8V3a1 1 0 0 1 1-1Z"/><path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2"/><line x1="8" y1="11" x2="16" y2="11"/><line x1="8" y1="15" x2="13" y2="15"/>',
    plus: '<line x1="12" y1="5" x2="12" y2="19"/><line x1="5" y1="12" x2="19" y2="12"/>',
    edit: '<path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/><path d="M18.5 2.5a2.12 2.12 0 0 1 3 3L12 15l-4 1 1-4Z"/>',
    trash: '<polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/><path d="M10 11v6M14 11v6"/><path d="M9 6V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2"/>',
    rotate: '<polyline points="1 4 1 10 7 10"/><path d="M3.5 15a9 9 0 1 0 2.1-9.36L1 10"/>',
    ban: '<circle cx="12" cy="12" r="9"/><line x1="5.6" y1="5.6" x2="18.4" y2="18.4"/>',
    link: '<path d="M10 13a5 5 0 0 0 7 0l3-3a5 5 0 0 0-7-7l-1.5 1.5"/><path d="M14 11a5 5 0 0 0-7 0l-3 3a5 5 0 0 0 7 7l1.5-1.5"/>',
    x: '<line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/>',
    search: '<circle cx="11" cy="11" r="7"/><line x1="21" y1="21" x2="16.65" y2="16.65"/>',
    clock: '<circle cx="12" cy="12" r="9"/><polyline points="12 7 12 12 15.5 14"/>',
    calendar: '<rect x="3" y="4" width="18" height="18" rx="2"/><line x1="16" y1="2" x2="16" y2="6"/><line x1="8" y1="2" x2="8" y2="6"/><line x1="3" y1="10" x2="21" y2="10"/>',
    alert: '<path d="M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0Z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/>',
    refresh: '<polyline points="23 4 23 10 17 10"/><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"/>',
    filter: '<polygon points="22 3 2 3 10 12.5 10 19 14 21 14 12.5 22 3"/>',
    user: '<path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/>'
  };

  function icon(name, size, cls) {
    var path = EXTRA_ICONS[name] || BASE_ICONS[name];
    if (!path) { return ''; }
    return '<svg class="task-svg-i ' + (cls || '') + '" width="' + (size || 16) + '" height="' + (size || 16) +
      '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" ' +
      'stroke-linejoin="round" aria-hidden="true">' + path + '</svg>';
  }

  var VIEWS = [
    { key: 'today', label: '今日待办', summaryKey: 'today' },
    { key: 'upcoming', label: '未来任务', summaryKey: 'upcoming' },
    { key: 'overdue', label: '已逾期', summaryKey: 'overdue' },
    { key: 'completed', label: '已完成', summaryKey: 'completed' },
    { key: 'cancelled', label: '已取消', summaryKey: null }
  ];

  var EMPTY_COPY = {
    today: { title: '今天没有待办任务', description: '清爽的一天，可以提前安排未来任务，或去跟进客户。' },
    upcoming: { title: '暂无未来任务', description: '创建任务时选择未来截止时间，任务会出现在这里。' },
    overdue: { title: '没有逾期任务', description: '所有待办任务都还在计划内，继续保持。' },
    completed: { title: '暂无已完成任务', description: '完成任务后会自动归档到该视图，并可随时重新打开。' },
    cancelled: { title: '暂无已取消任务', description: '取消的任务会保留在这里，可随时重新打开。' }
  };

  function esc(v) {
    return CRM.ui.esc(v === null || v === undefined ? '' : v);
  }

  function fmtNum(v) {
    var n = Number(v) || 0;
    return typeof CRM.ui.formatNumber === 'function' ? CRM.ui.formatNumber(n) : String(n);
  }

  function viewLabel(key) {
    for (var i = 0; i < VIEWS.length; i += 1) {
      if (VIEWS[i].key === key) { return VIEWS[i].label; }
    }
    return '任务';
  }

  function toLocalInput(value) {
    if (!value) { return ''; }
    var s = String(value).replace(' ', 'T');
    return s.length >= 16 ? s.slice(0, 16) : s;
  }

  function defaultDueInput() {
    var now = new Date();
    var d = new Date(now.getTime());
    if (now.getHours() >= 17) {
      d.setDate(d.getDate() + 1);
      d.setHours(12, 0, 0, 0);
    } else {
      d.setHours(18, 0, 0, 0);
    }
    function pad(n) { return (n < 10 ? '0' : '') + n; }
    return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate()) + 'T' + pad(d.getHours()) + ':00';
  }

  /* ---------- 共用子导航 Tabs：跟进记录 / 任务管理 ---------- */
  function subnavHTML(active) {
    var items = [
      { key: 'followups', label: '跟进记录', href: '#/followups' },
      { key: 'tasks', label: '任务管理', href: '#/tasks' }
    ];
    return '<nav class="tabs task-subnav" aria-label="跟进与任务">' + items.map(function (it) {
      return '<a class="tab' + (it.key === active ? ' active' : '') + '" href="' + it.href + '"' +
        (it.key === active ? ' aria-current="page"' : '') + '>' + it.label + '</a>';
    }).join('') + '</nav>';
  }

  function statCardHTML(key, label, iconName, tone, jumpView) {
    return '<div class="stat-card task-stat task-stat--' + tone + '" data-stat-card="' + key + '"' +
      (jumpView ? ' data-jump-view="' + jumpView + '" role="button" tabindex="0"' : '') + '>' +
      '<span class="stat-icon task-stat-icon">' + icon(iconName, 20) + '</span>' +
      '<span class="task-stat-text">' +
      '<span class="stat-value" data-stat="' + key + '">0</span>' +
      '<span class="stat-label">' + esc(label) + '</span>' +
      '</span></div>';
  }

  CRM.pages = CRM.pages || {};

  CRM.pages.tasks = {
    title: '任务管理',
    subtitle: '集中管理今日待办、未来计划与逾期任务',

    async render(container, route) {
      var q = (route && route.query) || {};
      var me = CRM.store.user || {};
      var meta = CRM.store.meta || {};
      var perms = meta.permissions || {};
      var isAdmin = me.role === 'admin' || !!perms.is_admin;
      var canManageTasks = isAdmin || perms.can_manage_tasks !== false;
      var canChooseOwner = isAdmin;
      var taskStatuses = (meta.task_statuses && meta.task_statuses.length) ? meta.task_statuses : ['待处理', '已完成', '已取消'];

      var startView = 'today';
      for (var vi = 0; vi < VIEWS.length; vi += 1) {
        if (q.view && VIEWS[vi].key === String(q.view)) { startView = String(q.view); }
      }

      var state = {
        view: startView,
        page: 1,
        page_size: 10,
        search: q.search ? String(q.search) : '',
        owner_id: q.owner_id ? String(q.owner_id) : '',
        customer_id: q.customer_id ? String(q.customer_id) : ''
      };

      var requestId = 0;
      var currentTasks = {};
      var users = [];
      var customerLabel = '';

      try {
        var ures = await CRM.api.get('/api/users/options');
        users = (ures && ures.users) || [];
      } catch (err) { users = []; }

      if (state.customer_id) {
        try {
          var cres = await CRM.api.get('/api/customers/' + encodeURIComponent(state.customer_id));
          customerLabel = (cres && cres.customer && cres.customer.company_name) || '';
        } catch (err) { customerLabel = ''; }
      }

      // 若等待下拉数据期间用户已切换路由，放弃本次渲染，避免覆盖新页面
      if (route && CRM.router.current && CRM.router.current !== route) { return; }

      var ownerFilterHTML = '';
      if (canChooseOwner) {
        ownerFilterHTML = '<div class="task-filter-item">' +
          '<select id="task-owner" class="select" aria-label="负责人">' +
          '<option value="">全部负责人</option>' +
          users.map(function (u) {
            return '<option value="' + esc(u.id) + '"' + (String(u.id) === state.owner_id ? ' selected' : '') + '>' +
              esc(u.name || u.username || '') + (u.role_label ? ' · ' + esc(u.role_label) : '') + '</option>';
          }).join('') +
          '</select></div>';
      }

      var viewTabsHTML = VIEWS.map(function (v) {
        return '<button type="button" class="tab task-view-tab' + (v.key === state.view ? ' active' : '') +
          '" data-view="' + v.key + '"' + (v.key === state.view ? ' aria-current="true"' : '') + '>' +
          '<span>' + esc(v.label) + '</span>' +
          '<span class="task-view-count" data-view-count="' + v.key + '" hidden></span>' +
          '</button>';
      }).join('');

      container.innerHTML =
        '<div class="page task-page task-tasks-page" id="tasks-page">' +
          '<div class="page-header task-page-head">' +
            '<div class="task-page-head-main">' +
              '<h1 class="page-title">任务管理</h1>' +
              '<p class="page-subtitle">' + (isAdmin ? '集中管理全部账号的待办、未来计划与逾期任务' : '仅展示本人任务：今日待办、未来计划与逾期事项') + '</p>' +
            '</div>' +
            '<div class="page-actions task-page-actions">' +
              (canManageTasks ? '<button type="button" class="btn btn-primary" id="task-new-btn">' + icon('plus', 16) + '<span>新建任务</span></button>' : '') +
            '</div>' +
          '</div>' +
          subnavHTML('tasks') +
          '<div class="task-stats task-stats--5" id="task-stats">' +
            statCardHTML('today', '今日待办', 'calendar', 'amber', 'today') +
            statCardHTML('upcoming', '未来任务', 'clock', 'blue', 'upcoming') +
            statCardHTML('overdue', '已逾期', 'alert', 'red', 'overdue') +
            statCardHTML('completed', '已完成', 'check', 'green', 'completed') +
            statCardHTML('pending', '待处理', 'clipboard', 'purple', null) +
          '</div>' +
          '<div class="card task-panel">' +
            '<div class="task-panel-head">' +
              '<div class="task-panel-title" id="task-panel-title">' + esc(viewLabel(state.view)) + '</div>' +
              '<div class="task-panel-sub" id="task-total-info"></div>' +
            '</div>' +
            '<div class="task-toolbar">' +
              '<div class="tabs task-view-tabs" id="task-view-tabs" role="tablist" aria-label="任务视图">' + viewTabsHTML + '</div>' +
              '<div class="task-toolbar-right">' +
                '<div class="search-box task-search-box">' + icon('search', 16) +
                  '<input id="task-search" class="input" type="search" autocomplete="off" placeholder="搜索任务标题 / 说明 / 客户" value="' + esc(state.search) + '">' +
                '</div>' +
                ownerFilterHTML +
                '<button type="button" class="btn btn-ghost task-refresh-btn" id="task-refresh" title="刷新任务列表">' + icon('refresh', 16) + '</button>' +
              '</div>' +
            '</div>' +
            '<div id="task-chip-row">' + chipHTML() + '</div>' +
            '<div class="task-list" id="task-list"></div>' +
            '<div class="task-list-foot" id="task-foot"></div>' +
          '</div>' +
        '</div>';

      var $ = function (sel) { return container.querySelector(sel); };
      var listEl = $('#task-list');
      var footEl = $('#task-foot');
      var pageInfoEl = $('#task-total-info');
      var panelTitleEl = $('#task-panel-title');
      var chipRowEl = $('#task-chip-row');
      var viewTabsEl = $('#task-view-tabs');

      function chipHTML() {
        if (!state.customer_id) { return ''; }
        var label = customerLabel || ('客户 #' + state.customer_id);
        return '<div class="task-chip-row">' +
          '<span class="chip active task-chip">' + icon('filter', 13) +
          '<span>仅看：' + esc(label) + '</span>' +
          '<button type="button" class="task-chip-x" data-clear-customer-filter aria-label="清除客户筛选">' + icon('x', 12) + '</button>' +
          '</span>' +
          '<button type="button" class="btn btn-ghost btn-sm task-chip-all" data-reset-task-filters>清除全部筛选</button>' +
          '</div>';
      }

      function statusBadgeHTML(status) {
        if (typeof CRM.ui.taskBadge === 'function') { return CRM.ui.taskBadge(status); }
        var cls = status === '已完成' ? 'badge-green' : (status === '已取消' ? 'badge-gray' : 'badge-blue');
        return '<span class="badge ' + cls + '">' + esc(status) + '</span>';
      }

      function taskItemHTML(t) {
        var cls = 'task-item';
        if (t.is_overdue) { cls += ' is-overdue'; }
        if (t.status === '已完成') { cls += ' is-done'; }
        if (t.status === '已取消') { cls += ' is-cancelled'; }

        var metaItems = [];
        if (t.customer_id) {
          metaItems.push('<span class="task-meta-item task-meta-customer">' + icon('link', 14) +
            '<a href="#/customers/' + encodeURIComponent(t.customer_id) + '" title="查看客户详情">' +
            esc(t.customer_name || ('客户 #' + t.customer_id)) + '</a></span>');
        } else {
          metaItems.push('<span class="task-meta-item task-meta-muted">' + icon('link', 14) + '未关联客户</span>');
        }
        metaItems.push('<span class="task-meta-item">' + icon('user', 14) + '负责人：' + esc(t.owner_name || '—') + '</span>');
        metaItems.push('<span class="task-meta-item' + (t.is_overdue ? ' task-meta-overdue' : '') + '">' +
          icon('clock', 14) + '截止：' + esc(CRM.ui.formatDateTime(t.due_at)) + '</span>');
        if (t.status === '已完成' && t.completed_at) {
          metaItems.push('<span class="task-meta-item">' + icon('check', 14) + '完成于：' +
            esc(CRM.ui.formatDateTime(t.completed_at)) + '</span>');
        }
        metaItems.push('<span class="task-meta-item task-meta-muted">创建人：' + esc(t.creator_name || '—') + '</span>');

        var badges = statusBadgeHTML(t.status);
        if (t.status === '待处理' && t.is_overdue) { badges += '<span class="badge badge-red">已逾期</span>'; }
        if (t.status === '待处理' && !t.is_overdue && t.is_today) { badges += '<span class="badge badge-amber">今日到期</span>'; }

        var actions = [];
        if (t.status === '待处理') {
          actions.push('<button type="button" class="btn btn-primary btn-sm task-act" data-act="complete" data-id="' + esc(t.id) + '">' + icon('check', 14) + '<span>完成</span></button>');
          actions.push('<button type="button" class="btn btn-ghost btn-sm task-act" data-act="edit" data-id="' + esc(t.id) + '">' + icon('edit', 14) + '<span>编辑</span></button>');
          actions.push('<button type="button" class="btn btn-ghost btn-sm task-act" data-act="cancel" data-id="' + esc(t.id) + '">' + icon('ban', 14) + '<span>取消</span></button>');
        } else {
          actions.push('<button type="button" class="btn btn-secondary btn-sm task-act" data-act="reopen" data-id="' + esc(t.id) + '">' + icon('rotate', 14) + '<span>重新打开</span></button>');
          actions.push('<button type="button" class="btn btn-ghost btn-sm task-act" data-act="edit" data-id="' + esc(t.id) + '">' + icon('edit', 14) + '<span>编辑</span></button>');
        }
        actions.push('<button type="button" class="btn btn-ghost btn-sm task-act task-act-danger" data-act="delete" data-id="' + esc(t.id) + '">' + icon('trash', 14) + '<span>删除</span></button>');

        return '<article class="' + cls + '" data-task-id="' + esc(t.id) + '">' +
          '<div class="task-item-main">' +
            '<div class="task-item-head">' +
              '<h3 class="task-item-title">' + esc(t.title) + '</h3>' +
              '<div class="task-item-badges">' + badges + '</div>' +
            '</div>' +
            '<div class="task-item-meta">' + metaItems.join('') + '</div>' +
            (t.description ? '<p class="task-item-desc" title="' + esc(t.description) + '">' + esc(t.description) + '</p>' : '') +
          '</div>' +
          '<div class="task-item-actions">' + actions.join('') + '</div>' +
        '</article>';
      }

      function emptyHTML() {
        var copy = EMPTY_COPY[state.view] || EMPTY_COPY.today;
        var filtered = state.search || state.owner_id || state.customer_id;
        var actionHTML = '';
        if (filtered) {
          actionHTML = '<button type="button" class="btn btn-secondary" data-reset-task-filters>' + icon('refresh', 15) + '<span>清除筛选</span></button>';
        } else if (state.view === 'today' || state.view === 'upcoming') {
          actionHTML = '<button type="button" class="btn btn-primary" data-new-task>' + icon('plus', 15) + '<span>新建任务</span></button>';
        }
        return CRM.ui.emptyState({
          title: filtered ? '没有符合条件的任务' : copy.title,
          description: filtered ? '尝试调整搜索关键词或负责人筛选，也可以清除筛选查看当前视图全部任务。' : copy.description,
          actionHtml: actionHTML
        });
      }

      function errorHTML(err) {
        return '<div class="task-error">' +
          '<span class="task-error-icon">' + icon('alert', 20) + '</span>' +
          '<div class="task-error-text">' +
          '<div class="task-error-title">加载任务失败</div>' +
          '<div class="task-error-msg">' + esc((err && err.message) || '请稍后重试') + '</div>' +
          '</div>' +
          '<button type="button" class="btn btn-secondary btn-sm" data-retry>重试</button>' +
          '</div>';
      }

      function updateViewTabs() {
        var buttons = container.querySelectorAll('.task-view-tab');
        for (var i = 0; i < buttons.length; i += 1) {
          var b = buttons[i];
          var active = b.getAttribute('data-view') === state.view;
          b.classList.toggle('active', active);
          if (active) { b.setAttribute('aria-current', 'true'); } else { b.removeAttribute('aria-current'); }
        }
        if (panelTitleEl) { panelTitleEl.textContent = viewLabel(state.view); }
      }

      function updateSummary(summary) {
        summary = summary || {};
        ['today', 'upcoming', 'overdue', 'completed', 'pending'].forEach(function (key) {
          var el = container.querySelector('[data-stat="' + key + '"]');
          if (el) { el.textContent = fmtNum(summary[key] || 0); }
        });
        VIEWS.forEach(function (v) {
          if (!v.summaryKey) { return; }
          var countEl = container.querySelector('[data-view-count="' + v.key + '"]');
          if (!countEl) { return; }
          var value = summary[v.summaryKey];
          if (typeof value === 'number') {
            countEl.textContent = fmtNum(value);
            countEl.hidden = false;
          } else {
            countEl.textContent = '';
            countEl.hidden = true;
          }
        });
        // 与 app.js 顶栏提醒口径保持一致：今日待办 + 已逾期
        if (typeof CRM.setTaskBadge === 'function') {
          CRM.setTaskBadge((Number(summary.today) || 0) + (Number(summary.overdue) || 0));
        }
      }

      function updatePagination(p) {
        if (!footEl) { return; }
        if (pageInfoEl) { pageInfoEl.textContent = p ? ('共 ' + fmtNum(p.total) + ' 条') : ''; }
        if (!p || !p.pages || p.pages <= 1) {
          footEl.innerHTML = '';
          return;
        }
        footEl.innerHTML = CRM.ui.paginationHTML(p);
        CRM.ui.bindPagination(footEl, function (page) {
          state.page = page;
          load();
          if (window.scrollTo) { window.scrollTo({ top: 0, behavior: 'smooth' }); }
        });
      }

      async function load() {
        var my = ++requestId;
        if (!listEl) { return; }
        listEl.innerHTML = '<div class="task-skeleton">' + CRM.ui.skeleton(4) + '</div>';
        if (footEl) { footEl.innerHTML = ''; }
        try {
          var data = await CRM.api.get('/api/tasks', {
            view: state.view,
            search: state.search,
            owner_id: state.owner_id,
            customer_id: state.customer_id,
            page: state.page,
            page_size: state.page_size
          });
          if (my !== requestId || !container.contains(listEl)) { return; }
          currentTasks = {};
          var rows = data.tasks || [];
          rows.forEach(function (t) { currentTasks[t.id] = t; });
          updateSummary(data.summary);
          updatePagination(data.pagination);
          listEl.innerHTML = rows.length ? rows.map(taskItemHTML).join('') : emptyHTML();
        } catch (err) {
          if (my !== requestId) { return; }
          listEl.innerHTML = errorHTML(err);
          if (pageInfoEl) { pageInfoEl.textContent = ''; }
          if (footEl) { footEl.innerHTML = ''; }
          CRM.ui.notifyError(err);
        }
      }

      /* 保存任务后，自动定位到任务实际所在的视图，避免“创建成功却看不到任务” */
      function targetViewFor(payload) {
        var status = payload && payload.status ? payload.status : '待处理';
        if (status === '已完成') { return 'completed'; }
        if (status === '已取消') { return 'cancelled'; }
        if (status !== '待处理') { return state.view; }
        var due = String((payload && payload.due_at) || '').slice(0, 10);
        var today = CRM.store.today || '';
        if (!due || !today) { return state.view; }
        if (due === today) { return 'today'; }
        return due > today ? 'upcoming' : 'overdue';
      }

      function switchView(view) {
        state.view = view;
        state.page = 1;
        updateViewTabs();
        load();
      }

      function resetTaskFilters() {
        state.search = '';
        state.owner_id = '';
        state.customer_id = '';
        state.page = 1;
        customerLabel = '';
        var searchEl = $('#task-search');
        var ownerEl = $('#task-owner');
        if (searchEl) { searchEl.value = ''; }
        if (ownerEl) { ownerEl.value = ''; }
        if (chipRowEl) { chipRowEl.innerHTML = ''; }
        load();
      }

      async function handleAction(action, id) {
        var task = currentTasks[id];
        if (!task) { return; }
        if (action === 'edit') { openTaskModal(task); return; }
        try {
          if (action === 'complete') {
            await CRM.api.post('/api/tasks/' + id + '/complete');
            CRM.ui.toast('任务已完成');
          } else if (action === 'reopen') {
            await CRM.api.post('/api/tasks/' + id + '/reopen');
            CRM.ui.toast('任务已重新打开');
          } else if (action === 'cancel') {
            var okCancel = await CRM.ui.confirm({
              title: '取消任务',
              message: '确认取消该任务？取消后可在“已取消”视图中重新打开。',
              confirmText: '确认取消'
            });
            if (!okCancel) { return; }
            await CRM.api.put('/api/tasks/' + id, { status: '已取消' });
            CRM.ui.toast('任务已取消');
          } else if (action === 'delete') {
            var okDelete = await CRM.ui.confirm({
              title: '删除任务',
              message: '确认删除该任务？删除后任务将从所有视图移除（软删除，由管理员在数据层保留）。',
              confirmText: '删除',
              danger: true
            });
            if (!okDelete) { return; }
            await CRM.api.del('/api/tasks/' + id);
            CRM.ui.toast('任务已删除');
          } else {
            return;
          }
          await load();
        } catch (err) {
          CRM.ui.notifyError(err);
        }
      }

      /* ---------- 新建 / 编辑任务弹窗 ---------- */
      async function openTaskModal(task) {
        var isEdit = !!task;
        var options = [];
        try {
          var res = await CRM.api.get('/api/users/options');
          options = (res && res.users) || [];
        } catch (err) {
          CRM.ui.notifyError(err);
          return;
        }

        var salesOnly = !isAdmin;
        var ownerId = isEdit ? task.owner_id : me.id;
        var ownerOptionsHTML = options.map(function (u) {
          return '<option value="' + esc(u.id) + '"' + (Number(u.id) === Number(ownerId) ? ' selected' : '') + '>' +
            esc(u.name || u.username || '') + (u.role_label ? ' · ' + esc(u.role_label) : '') + '</option>';
        }).join('');
        if (!ownerOptionsHTML) {
          ownerOptionsHTML = '<option value="' + esc(me.id) + '" selected>' + esc(me.name || me.username || '本人') + '</option>';
        }

        var selectedCustomer = isEdit && task.customer_id
          ? { id: task.customer_id, name: task.customer_name || ('客户 #' + task.customer_id) }
          : null;
        var dueValue = isEdit && task.due_at ? toLocalInput(task.due_at) : defaultDueInput();

        var statusFieldHTML = isEdit
          ? '<div class="task-form-field">' +
              '<label class="form-label" for="task-modal-status">状态</label>' +
              '<select class="select" id="task-modal-status" name="status">' +
                taskStatuses.map(function (s) {
                  return '<option value="' + esc(s) + '"' + (s === task.status ? ' selected' : '') + '>' + esc(s) + '</option>';
                }).join('') +
              '</select>' +
              '<p class="form-hint">也可在列表中直接完成 / 重新打开任务</p>' +
            '</div>'
          : '';

        var bodyHTML =
          '<form class="task-form" id="task-form" novalidate>' +
            '<div class="task-form-grid">' +
              '<div class="task-form-field task-form-field--full">' +
                '<label class="form-label" for="task-modal-title">任务名称<span class="req">*</span></label>' +
                '<input class="input" id="task-modal-title" name="title" maxlength="200" autocomplete="off" placeholder="例如：回访 Pacific Bridge 确认 11 月订舱计划" value="' + esc(isEdit ? task.title : '') + '">' +
              '</div>' +
              '<div class="task-form-field task-form-field--full">' +
                '<label class="form-label" for="task-modal-desc">任务说明</label>' +
                '<textarea class="textarea" id="task-modal-desc" name="description" rows="3" maxlength="2000" placeholder="补充任务背景、需要准备的材料等（选填）">' + esc(isEdit ? (task.description || '') : '') + '</textarea>' +
              '</div>' +
              '<div class="task-form-field task-form-field--full">' +
                '<label class="form-label" for="task-modal-cust-search">关联客户</label>' +
                '<div class="task-picker" id="task-picker">' +
                  '<div class="task-picker-selected" id="task-picker-selected"></div>' +
                  '<input class="input task-picker-input" id="task-modal-cust-search" type="text" autocomplete="off" placeholder="搜索客户名称 / 联系人 / 电话（可不关联）">' +
                  '<div class="task-picker-results" id="task-picker-results" hidden></div>' +
                '</div>' +
                '<p class="form-hint">关联客户后任务卡片可直达客户详情；负责人需具备该客户访问权限。</p>' +
              '</div>' +
              '<div class="task-form-field">' +
                '<label class="form-label" for="task-modal-owner">负责人</label>' +
                '<select class="select" id="task-modal-owner" name="owner_id"' + (salesOnly ? ' disabled' : '') + '>' + ownerOptionsHTML + '</select>' +
                (salesOnly ? '<p class="form-hint">业务账户任务默认由本人负责，不可指派给他人</p>' : '') +
              '</div>' +
              '<div class="task-form-field">' +
                '<label class="form-label" for="task-modal-due">截止时间<span class="req">*</span></label>' +
                '<input class="input" id="task-modal-due" name="due_at" type="datetime-local" value="' + esc(dueValue) + '">' +
              '</div>' +
              statusFieldHTML +
            '</div>' +
          '</form>';

        var footerHTML =
          '<button type="button" class="btn btn-secondary" data-modal-cancel>取消</button>' +
          '<button type="button" class="btn btn-primary" data-modal-save>' + (isEdit ? '保存修改' : '创建任务') + '</button>';

        var modal = CRM.ui.modal({
          title: isEdit ? '编辑任务' : '新建任务',
          subtitle: isEdit ? '修改任务信息、负责人或状态' : '创建后会出现在负责人对应的任务视图中',
          body: bodyHTML,
          footer: footerHTML,
          size: 'lg'
        });

        function find(sel) {
          var node = modal.el && modal.el.querySelector ? modal.el.querySelector(sel) : null;
          return node || document.querySelector(sel);
        }

        function renderSelectedCustomer() {
          var box = find('#task-picker-selected');
          if (!box) { return; }
          if (!selectedCustomer || !selectedCustomer.id) {
            box.innerHTML = '<span class="task-picker-empty">' + icon('user', 14) + '<span>未关联客户</span></span>';
            return;
          }
          box.innerHTML = '<span class="task-picker-chip">' + icon('link', 14) +
            '<span>' + esc(selectedCustomer.name || ('客户 #' + selectedCustomer.id)) + '</span>' +
            '<button type="button" class="task-picker-x" data-picker-clear aria-label="清除关联客户">' + icon('x', 12) + '</button>' +
            '</span>';
        }
        renderSelectedCustomer();

        var pickerInput = find('#task-modal-cust-search');
        var pickerResults = find('#task-picker-results');

        function hideResults() {
          if (pickerResults) {
            pickerResults.hidden = true;
            pickerResults.innerHTML = '';
          }
        }

        function renderResults(list) {
          if (!pickerResults) { return; }
          if (!list.length) {
            pickerResults.innerHTML = '<div class="task-picker-none">未找到匹配客户</div>';
            pickerResults.hidden = false;
            return;
          }
          pickerResults.innerHTML = list.map(function (c) {
            return '<button type="button" class="task-picker-option" data-picker-id="' + esc(c.id) +
              '" data-picker-name="' + esc(c.company_name) + '">' +
              '<span class="task-picker-option-name">' + esc(c.company_name) + '</span>' +
              '<span class="task-picker-option-meta">' + esc(c.customer_type || '') +
              (c.code ? ' · ' + esc(c.code) : '') + ' · 负责人：' + esc(c.owner_name || '—') + '</span>' +
              '</button>';
          }).join('');
          pickerResults.hidden = false;
        }

        var searchCustomers = CRM.ui.debounce(async function () {
          var kw = pickerInput ? pickerInput.value.trim() : '';
          if (!kw) { hideResults(); return; }
          try {
            var result = await CRM.api.get('/api/customers', { search: kw, page_size: 8 });
            renderResults((result && result.customers) || []);
          } catch (err) {
            CRM.ui.notifyError(err);
          }
        }, 260);

        if (pickerInput) {
          pickerInput.addEventListener('input', searchCustomers);
          pickerInput.addEventListener('blur', function () {
            window.setTimeout(hideResults, 180);
          });
        }
        if (pickerResults) {
          pickerResults.addEventListener('mousedown', function (e) {
            var opt = e.target.closest('[data-picker-id]');
            if (!opt) { return; }
            e.preventDefault();
            selectedCustomer = {
              id: opt.getAttribute('data-picker-id'),
              name: opt.getAttribute('data-picker-name')
            };
            if (pickerInput) { pickerInput.value = ''; }
            hideResults();
            renderSelectedCustomer();
          });
        }
        var pickerBox = find('#task-picker-selected');
        if (pickerBox) {
          pickerBox.addEventListener('click', function (e) {
            if (e.target.closest('[data-picker-clear]')) {
              selectedCustomer = null;
              renderSelectedCustomer();
            }
          });
        }

        function collectPayload() {
          var form = find('#task-form');
          if (!form) { return null; }
          var titleEl = form.querySelector('[name="title"]');
          var dueEl = form.querySelector('[name="due_at"]');
          var title = titleEl ? titleEl.value.trim() : '';
          if (!title) {
            CRM.ui.toast('请填写任务名称', 'error');
            if (titleEl) { titleEl.focus(); }
            return null;
          }
          var due = dueEl ? dueEl.value : '';
          if (!due) {
            CRM.ui.toast('请选择截止时间', 'error');
            if (dueEl) { dueEl.focus(); }
            return null;
          }
          var ownerEl = form.querySelector('[name="owner_id"]');
          var ownerValue = ownerEl && ownerEl.value ? Number(ownerEl.value) : me.id;
          if (salesOnly) { ownerValue = me.id; }
          var payload = {
            title: title,
            description: form.querySelector('[name="description"]') ? form.querySelector('[name="description"]').value.trim() : '',
            customer_id: selectedCustomer && selectedCustomer.id ? Number(selectedCustomer.id) : null,
            owner_id: ownerValue,
            due_at: due
          };
          var statusEl = form.querySelector('[name="status"]');
          if (statusEl) { payload.status = statusEl.value; }
          return payload;
        }

        async function save() {
          var payload = collectPayload();
          if (!payload) { return; }
          var saveBtn = find('[data-modal-save]');
          var oldText = saveBtn ? saveBtn.textContent : '';
          if (saveBtn) { saveBtn.disabled = true; saveBtn.textContent = '保存中…'; }
          try {
            if (isEdit) {
              await CRM.api.put('/api/tasks/' + task.id, payload);
              CRM.ui.toast('任务已更新');
            } else {
              await CRM.api.post('/api/tasks', payload);
              CRM.ui.toast('任务已创建');
            }
            modal.close();
            state.view = targetViewFor(payload);
            state.page = 1;
            updateViewTabs();
            await load();
          } catch (err) {
            CRM.ui.notifyError(err);
            if (saveBtn) { saveBtn.disabled = false; saveBtn.textContent = oldText; }
          }
        }

        var saveBtn = find('[data-modal-save]');
        var cancelBtn = find('[data-modal-cancel]');
        var form = find('#task-form');
        if (saveBtn) { saveBtn.addEventListener('click', save); }
        if (cancelBtn) { cancelBtn.addEventListener('click', function () { modal.close(); }); }
        if (form) {
          form.addEventListener('submit', function (e) {
            e.preventDefault();
            save();
          });
        }
        var titleInput = find('#task-modal-title');
        if (titleInput) {
          try { titleInput.focus(); } catch (err) { /* ignore */ }
        }
      }

      /* ---------- 事件绑定 ---------- */
      if ($('#task-new-btn')) {
        $('#task-new-btn').addEventListener('click', function () { openTaskModal(null); });
      }
      if ($('#task-refresh')) {
        $('#task-refresh').addEventListener('click', function () { load(); });
      }

      if (viewTabsEl) {
        viewTabsEl.addEventListener('click', function (e) {
          var btn = e.target.closest('[data-view]');
          if (!btn) { return; }
          switchView(btn.getAttribute('data-view'));
        });
      }

      var statsEl = $('#task-stats');
      if (statsEl) {
        statsEl.addEventListener('click', function (e) {
          var card = e.target.closest('[data-jump-view]');
          if (card) { switchView(card.getAttribute('data-jump-view')); }
        });
        statsEl.addEventListener('keydown', function (e) {
          if (e.key !== 'Enter' && e.key !== ' ') { return; }
          var card = e.target.closest('[data-jump-view]');
          if (card) {
            e.preventDefault();
            switchView(card.getAttribute('data-jump-view'));
          }
        });
      }

      var onTaskSearch = CRM.ui.debounce(function () {
        var input = $('#task-search');
        state.search = input ? input.value.trim() : '';
        state.page = 1;
        load();
      }, 320);
      if ($('#task-search')) { $('#task-search').addEventListener('input', onTaskSearch); }

      if ($('#task-owner')) {
        $('#task-owner').addEventListener('change', function (e) {
          state.owner_id = e.target.value;
          state.page = 1;
          load();
        });
      }

      if (chipRowEl) {
        chipRowEl.addEventListener('click', function (e) {
          if (e.target.closest('[data-clear-customer-filter]') || e.target.closest('[data-reset-task-filters]')) {
            resetTaskFilters();
          }
        });
      }

      if (listEl) {
        listEl.addEventListener('click', function (e) {
          var actBtn = e.target.closest('[data-act]');
          if (actBtn) {
            handleAction(actBtn.getAttribute('data-act'), Number(actBtn.getAttribute('data-id')));
            return;
          }
          if (e.target.closest('[data-new-task]')) { openTaskModal(null); return; }
          if (e.target.closest('[data-reset-task-filters]')) { resetTaskFilters(); return; }
          if (e.target.closest('[data-retry]')) { load(); }
        });
      }

      updateViewTabs();
      await load();
      if (String(q.new) === '1') {
        q.new = '';
        openTaskModal(null);
      }
    }
  };
})();
