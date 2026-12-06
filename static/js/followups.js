/* ==========================================================================
 * 跟进记录页  #/followups   —   FE3（跟进 / 任务前端）
 * 依赖：CRM.api / CRM.ui / CRM.store（契约见 docs/FRONTEND.md）
 * 职责：跟进记录筛选（搜索 / 跟进人 / 方式 / 日期范围）、时间线列表、分页、
 *       统计卡、空态 / 加载态 / 错误态；顶部与任务页共用子导航 Tabs。
 * ========================================================================== */
(function () {
  'use strict';

  var CRM = window.CRM;
  if (!CRM) { return; }

  var METHOD_BADGE = {
    '电话': 'blue', '微信': 'green', '邮件': 'purple', '陌拜': 'cyan', '拜访': 'teal',
    '展会': 'orange', '面谈': 'amber', '其他': 'gray'
  };
  var DEFAULT_METHODS = ['电话', '微信', '邮件', '陌拜', '拜访', '展会', '面谈', '其他'];
  var KIND_LABELS = { '开发': '开发过程', '合作': '合作跟进' };

  /* ---------- 本地内联图标：不依赖 core 图标名，保证页面自洽 ---------- */
  var ICONS = {
    clock: '<circle cx="12" cy="12" r="9"/><polyline points="12 7 12 12 15.5 14"/>',
    calendar: '<rect x="3" y="4" width="18" height="18" rx="2"/><line x1="16" y1="2" x2="16" y2="6"/><line x1="8" y1="2" x2="8" y2="6"/><line x1="3" y1="10" x2="21" y2="10"/>',
    search: '<circle cx="11" cy="11" r="7"/><line x1="21" y1="21" x2="16.65" y2="16.65"/>',
    filter: '<polygon points="22 3 2 3 10 12.5 10 19 14 21 14 12.5 22 3"/>',
    alert: '<path d="M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0Z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/>',
    inbox: '<polyline points="22 12 16 12 14 15 10 15 8 12 2 12"/><path d="M5.45 5.11 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11Z"/>',
    refresh: '<polyline points="23 4 23 10 17 10"/><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"/>',
    user: '<path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/>',
    x: '<line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/>'
  };

  function icon(name, size, cls) {
    var path = ICONS[name];
    if (!path) { return ''; }
    return '<svg class="task-svg-i ' + (cls || '') + '" width="' + (size || 16) + '" height="' + (size || 16) +
      '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" ' +
      'stroke-linejoin="round" aria-hidden="true">' + path + '</svg>';
  }

  // 与 tasks.js 共用同一套本地图标（index.html 中 followups.js 先于 tasks.js 加载）
  window.fe3Icon = icon;
  window.fe3Icons = ICONS;

  function esc(v) {
    return CRM.ui.esc(v === null || v === undefined ? '' : v);
  }

  function fmtNum(v) {
    var n = Number(v) || 0;
    return typeof CRM.ui.formatNumber === 'function' ? CRM.ui.formatNumber(n) : String(n);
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

  function methodBadge(method) {
    var color = METHOD_BADGE[method] || 'gray';
    return '<span class="badge badge-' + color + ' task-method-badge">' + esc(method || '其他') + '</span>';
  }

  function statCardHTML(key, label, iconName, tone) {
    return '<div class="stat-card task-stat task-stat--' + tone + '" data-stat-card="' + key + '">' +
      '<span class="stat-icon task-stat-icon">' + icon(iconName, 20) + '</span>' +
      '<span class="task-stat-text">' +
      '<span class="stat-value" data-stat="' + key + '">0</span>' +
      '<span class="stat-label">' + esc(label) + '</span>' +
      '</span></div>';
  }

  function fieldHTML(label, value) {
    return '<div class="task-fu-field">' +
      '<span class="task-fu-label">' + esc(label) + '</span>' +
      '<div class="task-fu-value">' + esc(value).replace(/\n/g, '<br>') + '</div>' +
      '</div>';
  }

  CRM.pages = CRM.pages || {};

  CRM.pages.followups = {
    title: '跟进记录',
    subtitle: '所有跟进独立留痕，不覆盖历史',

    async render(container, route) {
      var q = (route && route.query) || {};
      var meta = CRM.store.meta || {};
      var methods = (meta.follow_methods && meta.follow_methods.length) ? meta.follow_methods : DEFAULT_METHODS;
      var state = {
        page: 1,
        page_size: 10,
        search: q.search ? String(q.search) : '',
        user_id: q.user_id ? String(q.user_id) : '',
        method: q.method ? String(q.method) : '',
        kind: q.kind ? String(q.kind) : '',
        from: q.from ? String(q.from) : '',
        to: q.to ? String(q.to) : '',
        customer_id: q.customer_id ? String(q.customer_id) : ''
      };
      var requestId = 0;
      var customerLabel = '';

      /* 跟进人下拉（/api/users/options 已按权限收敛：销售仅自己） */
      var users = [];
      try {
        var ures = await CRM.api.get('/api/users/options');
        users = (ures && ures.users) || [];
      } catch (err) {
        users = [];
      }

      /* 若从客户详情带了 customer_id，取客户名用于筛选 chip */
      if (state.customer_id) {
        try {
          var cres = await CRM.api.get('/api/customers/' + encodeURIComponent(state.customer_id));
          customerLabel = (cres && cres.customer && cres.customer.company_name) || '';
        } catch (err) { customerLabel = ''; }
      }

      // 若等待下拉数据期间用户已切换路由，放弃本次渲染，避免覆盖新页面
      if (route && CRM.router.current && CRM.router.current !== route) { return; }

      var userOptionsHTML = '<option value="">全部跟进人</option>' + users.map(function (u) {
        return '<option value="' + esc(u.id) + '"' + (String(u.id) === state.user_id ? ' selected' : '') + '>' +
          esc(u.name || u.username || '') + (u.role_label ? ' · ' + esc(u.role_label) : '') + '</option>';
      }).join('');

      var methodOptionsHTML = '<option value="">全部方式</option>' + methods.map(function (m) {
        return '<option value="' + esc(m) + '"' + (String(m) === state.method ? ' selected' : '') + '>' + esc(m) + '</option>';
      }).join('');

      function chipHTML() {
        if (!state.customer_id) { return ''; }
        var label = customerLabel || ('客户 #' + state.customer_id);
        return '<div class="task-chip-row">' +
          '<span class="chip active task-chip">' + icon('filter', 13) +
          '<span>仅看：' + esc(label) + '</span>' +
          '<button type="button" class="task-chip-x" data-clear-customer-filter aria-label="清除客户筛选">' + icon('x', 12) + '</button>' +
          '</span>' +
          '<button type="button" class="btn btn-ghost btn-sm task-chip-all" data-clear-customer-filter>查看全部客户</button>' +
          '</div>';
      }

      container.innerHTML =
        '<div class="page task-page task-followups-page" id="followups-page">' +
          '<div class="page-header task-page-head">' +
            '<div class="task-page-head-main">' +
              '<h1 class="page-title">跟进记录</h1>' +
              '<p class="page-subtitle">所有跟进独立留痕，不覆盖历史</p>' +
            '</div>' +
            '<div class="page-actions task-page-actions">' +
              '<a class="btn btn-secondary" href="#/customers">' + icon('user', 16) + '<span>客户管理</span></a>' +
            '</div>' +
          '</div>' +
          subnavHTML('followups') +
          '<div class="task-stats task-stats--3" id="fu-stats">' +
            statCardHTML('total', '跟进记录总数', 'inbox', 'blue') +
            statCardHTML('month', '本月跟进', 'calendar', 'green') +
            statCardHTML('today', '今日跟进', 'clock', 'amber') +
          '</div>' +
          '<div class="filter-bar task-filter">' +
            '<div class="filter-row task-filter-row">' +
              '<div class="task-filter-item task-filter-search">' +
                '<div class="search-box task-search-box">' + icon('search', 16) +
                  '<input id="fu-search" class="input" type="search" autocomplete="off" placeholder="搜索客户 / 沟通内容 / 结果" value="' + esc(state.search) + '">' +
                '</div>' +
              '</div>' +
              '<div class="task-filter-item">' +
                '<select id="fu-user" class="select" aria-label="跟进人">' + userOptionsHTML + '</select>' +
              '</div>' +
              '<div class="task-filter-item">' +
                '<select id="fu-kind" class="select" aria-label="记录类型">' +
                  '<option value="">全部类型</option>' +
                  '<option value="开发"' + (state.kind === '开发' ? ' selected' : '') + '>开发过程</option>' +
                  '<option value="合作"' + (state.kind === '合作' ? ' selected' : '') + '>合作跟进</option>' +
                '</select>' +
              '</div>' +
              '<div class="task-filter-item">' +
                '<select id="fu-method" class="select" aria-label="跟进方式">' + methodOptionsHTML + '</select>' +
              '</div>' +
              '<div class="task-filter-item task-filter-dates">' +
                '<span class="task-filter-caption">跟进日期</span>' +
                '<input type="date" id="fu-from" class="input" aria-label="开始日期" value="' + esc(state.from) + '">' +
                '<span class="task-date-sep">至</span>' +
                '<input type="date" id="fu-to" class="input" aria-label="结束日期" value="' + esc(state.to) + '">' +
              '</div>' +
              '<div class="task-filter-item task-filter-actions">' +
                '<button type="button" class="btn btn-ghost" id="fu-reset">' + icon('refresh', 15) + '<span>重置</span></button>' +
              '</div>' +
            '</div>' +
          '</div>' +
          '<div id="fu-chip-row">' + chipHTML() + '</div>' +
          '<div class="card task-panel task-fu-panel">' +
            '<div class="task-panel-head">' +
              '<div class="task-panel-title">跟进时间线</div>' +
              '<div class="task-panel-sub" id="fu-total-info"></div>' +
            '</div>' +
            '<div class="task-timeline" id="fu-list"></div>' +
            '<div class="task-list-foot" id="fu-foot"></div>' +
          '</div>' +
        '</div>';

      var $ = function (sel) { return container.querySelector(sel); };
      var listEl = $('#fu-list');
      var footEl = $('#fu-foot');
      var pageInfoEl = $('#fu-total-info');
      var chipRowEl = $('#fu-chip-row');

      function emptyHTML() {
        var filtered = state.search || state.user_id || state.method || state.kind || state.from || state.to || state.customer_id;
        if (filtered) {
          return CRM.ui.emptyState({
            title: '没有符合条件的跟进记录',
            description: '尝试调整搜索关键词或筛选条件，也可以重置筛选查看全部跟进。',
            actionHtml: '<button type="button" class="btn btn-secondary" data-reset-inline>' + icon('refresh', 15) + '<span>重置筛选</span></button>'
          });
        }
        return CRM.ui.emptyState({
          title: '还没有跟进记录',
          description: '在客户详情页新增跟进后，这里会按跟进时间独立留痕，历史记录不会被覆盖。',
          actionHtml: '<a class="btn btn-primary" href="#/customers">前往客户列表</a>'
        });
      }

      function errorHTML(err) {
        return '<div class="task-error">' +
          '<span class="task-error-icon">' + icon('alert', 20) + '</span>' +
          '<div class="task-error-text">' +
          '<div class="task-error-title">加载跟进记录失败</div>' +
          '<div class="task-error-msg">' + esc((err && err.message) || '请稍后重试') + '</div>' +
          '</div>' +
          '<button type="button" class="btn btn-secondary btn-sm" data-retry>重试</button>' +
          '</div>';
      }

      function itemHTML(f) {
        var isDev = (f.kind || '开发') === '开发';
        var details = '';
        if (f.content) { details += fieldHTML(isDev ? '本次开发动作' : '沟通内容', f.content); }
        if (f.feedback) { details += fieldHTML('客户反馈', f.feedback); }
        if (f.result) { details += fieldHTML(isDev ? '开发结果' : '合作情况', f.result); }
        if (f.objection) { details += fieldHTML(isDev ? '卡点 / 异议' : '异常 / 问题', f.objection); }
        if (f.next_plan) { details += fieldHTML(isDev ? '下一步计划' : '下一步动作', f.next_plan); }

        var nextHTML = '';
        if (f.next_follow_at) {
          var overdue = typeof CRM.ui.isOverdue === 'function' ? CRM.ui.isOverdue(f.next_follow_at) : false;
          nextHTML = '<div class="task-fu-next' + (overdue ? ' is-overdue' : '') + '">' + icon('calendar', 14) +
            '<span>下次跟进：' + esc(CRM.ui.formatDateTime(f.next_follow_at)) + '</span>' +
            (overdue ? '<span class="badge badge-red">已逾期</span>' : '') + '</div>';
        }

        return '<article class="task-fu-item" data-followup-id="' + esc(f.id) + '">' +
          '<div class="task-fu-rail" aria-hidden="true"><span class="task-fu-dot"></span></div>' +
          '<div class="task-fu-card">' +
            '<header class="task-fu-head">' +
              '<div class="task-fu-title">' +
                '<a class="task-fu-customer" href="#/customers/' + encodeURIComponent(f.customer_id) + '">' +
                  esc(f.customer_name || '未知客户') + '</a>' +
                (f.customer_type ? CRM.ui.typeBadge(f.customer_type) : '') +
                (f.cooperation_status && CRM.profile && CRM.profile.coopBadge ? CRM.profile.coopBadge(f.cooperation_status) : '') +
                (f.customer_stage ? CRM.ui.stageBadge(f.customer_stage) : '') +
              '</div>' +
              '<div class="task-fu-time" title="跟进时间">' + icon('clock', 14) +
                '<span>' + esc(CRM.ui.formatDateTime(f.follow_time)) + '</span></div>' +
            '</header>' +
            '<div class="task-fu-meta">' +
              '<span class="badge ' + (isDev ? 'badge-dev' : 'badge-coop') + '">' + esc(KIND_LABELS[f.kind || '开发'] || '') + '</span>' +
              methodBadge(f.method) +
              '<span class="task-fu-user">' +
                (typeof CRM.ui.avatar === 'function' ? CRM.ui.avatar(f.user_name || '—', 20) : '') +
                '<span>跟进人：' + esc(f.user_name || '未记录') + '</span>' +
              '</span>' +
            '</div>' +
            (details
              ? '<div class="task-fu-body">' + details + '</div>'
              : '<div class="task-fu-body task-fu-body--empty">未填写沟通详情</div>') +
            nextHTML +
          '</div>' +
        '</article>';
      }

      function updateStats(summary) {
        summary = summary || {};
        var map = { total: summary.total || 0, month: summary.month_count || 0, today: summary.today_count || 0 };
        Object.keys(map).forEach(function (key) {
          var el = container.querySelector('[data-stat="' + key + '"]');
          if (el) { el.textContent = fmtNum(map[key]); }
        });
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
          var data = await CRM.api.get('/api/followups', {
            search: state.search,
            user_id: state.user_id,
            method: state.method,
            kind: state.kind,
            from: state.from,
            to: state.to,
            customer_id: state.customer_id,
            page: state.page,
            page_size: state.page_size
          });
          if (my !== requestId || !container.contains(listEl)) { return; }
          updateStats(data.summary);
          updatePagination(data.pagination);
          var rows = data.followups || [];
          listEl.innerHTML = rows.length ? rows.map(itemHTML).join('') : emptyHTML();
        } catch (err) {
          if (my !== requestId) { return; }
          listEl.innerHTML = errorHTML(err);
          if (pageInfoEl) { pageInfoEl.textContent = ''; }
          if (footEl) { footEl.innerHTML = ''; }
          CRM.ui.notifyError(err);
        }
      }

      function resetFilters() {
        state.search = '';
        state.user_id = '';
        state.method = '';
        state.kind = '';
        state.from = '';
        state.to = '';
        state.customer_id = '';
        state.page = 1;
        customerLabel = '';
        var search = $('#fu-search');
        var user = $('#fu-user');
        var method = $('#fu-method');
        var kindSel = $('#fu-kind');
        var from = $('#fu-from');
        var to = $('#fu-to');
        if (search) { search.value = ''; }
        if (user) { user.value = ''; }
        if (method) { method.value = ''; }
        if (kindSel) { kindSel.value = ''; }
        if (from) { from.value = ''; }
        if (to) { to.value = ''; }
        if (chipRowEl) { chipRowEl.innerHTML = ''; }
        load();
      }

      function applyFilterChange() {
        state.page = 1;
        load();
      }

      /* ---------- 事件绑定 ---------- */
      var onSearch = CRM.ui.debounce(function () {
        var input = $('#fu-search');
        state.search = input ? input.value.trim() : '';
        applyFilterChange();
      }, 320);

      if ($('#fu-search')) { $('#fu-search').addEventListener('input', onSearch); }
      if ($('#fu-user')) {
        $('#fu-user').addEventListener('change', function (e) {
          state.user_id = e.target.value;
          applyFilterChange();
        });
      }
      if ($('#fu-method')) {
        $('#fu-method').addEventListener('change', function (e) {
          state.method = e.target.value;
          applyFilterChange();
        });
      }
      if ($('#fu-kind')) {
        $('#fu-kind').addEventListener('change', function (e) {
          state.kind = e.target.value;
          applyFilterChange();
        });
      }
      ['from', 'to'].forEach(function (key) {
        var el = $('#fu-' + key);
        if (el) {
          el.addEventListener('change', function (e) {
            state[key] = e.target.value;
            applyFilterChange();
          });
        }
      });
      if ($('#fu-reset')) { $('#fu-reset').addEventListener('click', resetFilters); }

      if (chipRowEl) {
        chipRowEl.addEventListener('click', function (e) {
          if (e.target.closest('[data-clear-customer-filter]')) {
            state.customer_id = '';
            state.page = 1;
            chipRowEl.innerHTML = '';
            load();
          }
        });
      }

      if (listEl) {
        listEl.addEventListener('click', function (e) {
          if (e.target.closest('[data-retry]')) { load(); return; }
          if (e.target.closest('[data-reset-inline]')) { resetFilters(); }
        });
      }

      await load();
    }
  };
})();
