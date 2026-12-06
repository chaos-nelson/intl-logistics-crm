/* 国际物流CRM · dashboard.js
 * 工作台页面：真实数据来自 GET /api/dashboard。
 * 仅处理展示与交互，所有请求/弹窗/提示复用 core.js 的 CRM.api / CRM.ui。
 */
(function () {
  'use strict';

  const CRM = window.CRM;
  const ui = CRM.ui;
  const api = CRM.api;
  const esc = ui.esc;

  const DASHBOARD_ENDPOINT = '/api/dashboard';
  const ICON_CHECK = ui.icon('check', 13);

  /* ------------------------------------------------------------------ */
  /* Small helpers                                                       */
  /* ------------------------------------------------------------------ */
  function num(v) {
    return Number(v) || 0;
  }

  function can(flag) {
    const perms = (CRM.store.meta && CRM.store.meta.permissions) || {};
    return perms[flag] !== false;
  }

  function greetingText(hour) {
    if (hour < 6) return '凌晨好';
    if (hour < 9) return '早上好';
    if (hour < 12) return '上午好';
    if (hour < 14) return '中午好';
    if (hour < 18) return '下午好';
    return '晚上好';
  }

  function datasetFor(data) {
    const when = ui.parseDate(data.server_time) || new Date();
    const weekday = data.weekday || ['周日', '周一', '周二', '周三', '周四', '周五', '周六'][when.getDay()];
    return {
      dateLabel: `${when.getFullYear()}年${when.getMonth() + 1}月${when.getDate()}日 ${weekday}`,
      greeting: greetingText(when.getHours())
    };
  }

  function navigateLink(path) {
    return `href="#${esc(path)}" data-go="${esc(path)}"`;
  }

  function card(options) {
    const o = options || {};
    const iconTone = o.iconTone ? ' ' + o.iconTone : '';
    const headExtra = o.extra || '';
    const link = o.linkPath
      ? `<a class="dash-link" ${navigateLink(o.linkPath)}>${esc(o.linkText || '查看全部')}${ui.icon('chevronRight', 13)}</a>`
      : '';
    return `<section class="card${o.cardCls ? ' ' + o.cardCls : ''}">
      <div class="dash-card-head">
        <div class="dash-card-title"><span class="dash-title-icon${iconTone}">${ui.icon(o.icon || 'chart', 15)}</span>${esc(o.title || '')}</div>
        <div class="dash-head-extra">${headExtra}${link}</div>
      </div>
      <div class="card-body">${o.body || ''}</div>
    </section>`;
  }

  function miniEmpty(iconName, text, actionHtml) {
    return `<div class="dash-empty-mini">${ui.icon(iconName || 'inbox', 26)}<span>${esc(text || '暂无数据')}</span>${actionHtml || ''}</div>`;
  }

  function customerHref(id) {
    return id ? `/customers/${id}` : '/customers';
  }

  /* ------------------------------------------------------------------ */
  /* Hero                                                               */
  /* ------------------------------------------------------------------ */
  function heroHtml(data) {
    const info = datasetFor(data);
    const user = CRM.store.user || {};
    const taskSummary = data.task_summary || {};
    const todayTasks = num(taskSummary.today);
    const overdueTasks = num(taskSummary.overdue);
    const customerSummary = data.customer_summary || {};
    const team = data.team_summary;
    const teamChip = team
      ? `<span class="dash-hero-chips">${ui.icon('customers', 13)} 全部客户 ${ui.formatNumber(team.customers)} 家</span>`
      : '';

    return `<section class="dash-hero">
      <div class="dash-hero-main">
        <div class="dash-greeting">${esc(info.dateLabel)} · ${esc(data.scope_label || '我的客户')}</div>
        <h1>${esc(info.greeting)}，${esc(user.name || '欢迎回来')}</h1>
        <div class="dash-hero-sub">
          <span>${ui.icon('customers', 14)} 管理 ${ui.formatNumber(customerSummary.total)} 家客户</span>
          <span>${ui.icon('calendar', 14)} 今日待办 <b>${ui.formatNumber(todayTasks)}</b> 项</span>
          <span class="dash-hero-chips${overdueTasks > 0 ? ' danger' : ''}">${ui.icon('alert', 13)} 逾期 ${ui.formatNumber(overdueTasks)} 项</span>
          ${teamChip}
        </div>
      </div>
      <div class="dash-hero-actions">
        ${can('can_create_customer') ? `<a class="btn btn-primary" ${navigateLink('/customers?new=1')}>${ui.icon('plus', 16)}<span>新建客户</span></a>` : ''}
        ${can('can_manage_tasks') ? `<a class="btn btn-secondary" ${navigateLink('/tasks?new=1')}>${ui.icon('plusCircle', 16)}<span>新增任务</span></a>` : ''}
      </div>
    </section>`;
  }

  /* ------------------------------------------------------------------ */
  /* Customer overview stat cards                                        */
  /* ------------------------------------------------------------------ */
  function statsHtml(data) {
    const cs = data.customer_summary || {};
    const fu = data.followup_summary || {};
    const total = num(cs.total);
    const share = (v) => (total ? Math.round((num(v) / total) * 100) : 0);

    const cards = [
      {
        label: '客户总数', value: ui.formatNumber(cs.total), icon: 'customers', color: 'blue',
        href: '#/customers', foot: `${ui.formatNumber(cs.direct)} 直客 · ${ui.formatNumber(cs.peer)} 同行 · 月均 ${ui.formatNumber(cs.volume_total)} TEU`
      },
      {
        label: '已合作', value: ui.formatNumber(cs.cooperating), icon: 'checkCircle', color: 'green',
        href: '#/customers?cooperation_status=' + encodeURIComponent('已合作'), foot: `占客户总数 ${share(cs.cooperating)}%`
      },
      {
        label: '未合作', value: ui.formatNumber(cs.developing), icon: 'target', color: 'purple',
        href: '#/customers?cooperation_status=' + encodeURIComponent('未合作'), foot: `开发中，含已报价 ${ui.formatNumber(cs.quoting)} 家`
      },
      {
        label: '合作预警', value: ui.formatNumber(cs.at_risk), icon: 'alert', color: 'red',
        href: '#/customers?coop_health=' + encodeURIComponent('预警'), foot: num(cs.at_risk) > 0 ? '健康度预警 / 流失风险' : '合作客户全部健康'
      },
      {
        label: '本月新增', value: ui.formatNumber(cs.month_new), icon: 'trending', color: 'teal',
        href: '#/customers', foot: '本月新建客户档案'
      },
      {
        label: '本月跟进', value: ui.formatNumber(fu.month), icon: 'followup', color: 'green',
        href: '#/followups', foot: `今日已跟进 ${ui.formatNumber(fu.today)} 次`
      },
      {
        label: '待跟进', value: ui.formatNumber(cs.pending), icon: 'clock', color: 'amber',
        href: '#/customers?follow=pending', foot: '已安排下次跟进'
      },
      {
        label: '逾期跟进', value: ui.formatNumber(cs.overdue), icon: 'alert', color: 'red',
        href: '#/customers?follow=overdue', foot: num(cs.overdue) > 0 ? '需尽快联系客户' : '暂无逾期客户'
      }
    ];

    return `<div class="dash-stats">${cards.map((c) => ui.statCard(c)).join('')}</div>`;
  }

  /* ------------------------------------------------------------------ */
  /* Stage distribution                                                 */
  /* ------------------------------------------------------------------ */
  function stageHtml(data) {
    const list = data.stage_counts || [];
    const total = list.reduce((sum, item) => sum + num(item.count), 0);
    const max = Math.max(1, ...list.map((item) => num(item.count)));
    const stageColors = (CRM.constants && CRM.constants.STAGE_COLOR) || {};
    const groups = (CRM.store.meta && CRM.store.meta.stage_group) || {};
    let lastGroup = '';
    const groupHead = (g) =>
      `<div class="dash-stage-group"><span class="dash-stage-group-label">${esc(g)}</span><span class="dash-stage-group-hint">${g === '已合作' ? '经营跟进' : '开发推进'}</span></div>`;

    const body = total
      ? `<div class="dash-stage-list">${list.map((item) => {
        const color = stageColors[item.stage] || '#94a3b8';
        const width = Math.round((num(item.count) / max) * 100);
        const pct = (num(item.count) / total) * 100;
        const path = '/customers?stage=' + encodeURIComponent(item.stage);
        const group = groups[item.stage] || '';
        let head = '';
        if (group && group !== lastGroup) {
          lastGroup = group;
          head = groupHead(group);
        }
        return head + `<a class="dash-stage-row" ${navigateLink(path)} title="${esc(item.stage)}：${ui.formatNumber(item.count)} 家客户">
          <span class="dash-stage-name"><span class="dash-stage-dot" style="background:${color}"></span>${esc(item.stage)}</span>
          <span class="dash-stage-track"><span class="dash-stage-bar" data-width="${width}" style="background:${color}"></span></span>
          <span class="dash-stage-meta"><b class="dash-stage-count">${ui.formatNumber(item.count)}</b><span class="dash-stage-pct">${pct.toFixed(1)}%</span></span>
        </a>`;
      }).join('')}</div>`
      : ui.emptyState({
        icon: 'chart',
        title: '暂无客户阶段数据',
        description: '新增客户并推进阶段后，这里会展示阶段分布。',
        actionHtml: `<a class="btn btn-primary btn-sm" ${navigateLink('/customers?new=1')}>新建客户</a>`
      });

    return card({
      title: '客户阶段分布',
      icon: 'chart',
      extra: `<span class="dash-total-badge">共 <b>${ui.formatNumber(total)}</b> 家</span>`,
      linkPath: '/customers',
      linkText: '客户列表',
      body
    });
  }

  /* ------------------------------------------------------------------ */
  /* Tasks                                                              */
  /* ------------------------------------------------------------------ */
  function isOverdueTime(value) {
    return ui.isOverdue(value);
  }

  function taskItemHtml(task, overdueStyle) {
    const title = task.title || '未命名任务';
    const dueAt = task.due_at ? ui.formatDateTime(task.due_at) : '';
    const dueClass = overdueStyle ? 'is-late' : (ui.isToday(task.due_at) ? 'is-today' : '');
    const customer = task.customer_id
      ? `<a ${navigateLink(customerHref(task.customer_id))}>${ui.icon('briefcase', 12)}${esc(task.company_name || task.customer_code || '关联客户')}</a>`
      : '';
    return `<div class="dash-task${overdueStyle ? ' dash-task--overdue' : ''}">
      <button type="button" class="dash-check" data-complete-task="${esc(task.id)}" title="标记为已完成" aria-label="完成任务：${esc(title)}">${ICON_CHECK}</button>
      <div class="dash-task-main">
        <div class="dash-task-title"><a ${navigateLink('/tasks')}>${esc(title)}</a></div>
        <div class="dash-task-meta">
          ${customer}
          ${dueAt ? `<span class="${dueClass}">${ui.icon('clock', 12)}${esc(dueAt)}</span>` : ''}
          ${task.owner_name ? `<span class="dash-task-owner">${ui.icon('user', 12)}${esc(task.owner_name)}</span>` : ''}
        </div>
      </div>
    </div>`;
  }

  function todayTasksHtml(data) {
    const tasks = data.today_tasks || [];
    const summary = data.task_summary || {};
    const total = num(summary.today);
    const list = tasks.length
      ? `<div class="dash-task-list">${tasks.map((t) => taskItemHtml(t, isOverdueTime(t.due_at))).join('')}</div>`
      : ui.emptyState({
        icon: 'checkCircle',
        title: '今日暂无待办任务',
        description: '今天没有待处理任务，可以去任务管理安排后续跟进。',
        actionHtml: `<a class="btn btn-secondary btn-sm" ${navigateLink('/tasks')}>任务管理</a>`
      });
    const foot = `<div class="dash-task-foot">
      <span>${ui.icon('calendar', 12)}未来 ${ui.formatNumber(summary.upcoming)} 项</span>
      <span>${ui.icon('checkCircle', 12)}已完成 ${ui.formatNumber(summary.completed)} 项</span>
      <a class="dash-link" ${navigateLink('/tasks')}>查看全部${ui.icon('chevronRight', 12)}</a>
    </div>`;
    return card({
      title: '今日待办',
      icon: 'checkCircle',
      iconTone: 'teal',
      extra: `<span class="dash-total-badge">今日 <b>${ui.formatNumber(total)}</b> 项</span>`,
      linkPath: '/tasks',
      linkText: '全部任务',
      body: list + foot
    });
  }

  function overdueTasksHtml(data) {
    const tasks = data.overdue_tasks || [];
    const total = num((data.task_summary || {}).overdue);
    const body = tasks.length
      ? `<div class="dash-task-list">${tasks.map((t) => taskItemHtml(t, true)).join('')}</div>`
      : miniEmpty('checkCircle', '太好了，当前没有逾期任务');
    return card({
      title: '逾期任务',
      icon: 'alert',
      iconTone: 'red',
      cardCls: 'dash-overdue-card',
      extra: `<span class="dash-total-badge">逾期 <b>${ui.formatNumber(total)}</b> 项</span>`,
      linkPath: '/tasks',
      linkText: '任务管理',
      body
    });
  }

  function upcomingTasksHtml(data) {
    const tasks = data.upcoming_tasks || [];
    const total = num((data.task_summary || {}).upcoming);
    const body = tasks.length
      ? `<div class="dash-task-list">${tasks.map((t) => taskItemHtml(t, false)).join('')}</div>`
      : miniEmpty('calendar', '近期没有待处理任务');
    return card({
      title: '即将到期',
      icon: 'calendar',
      iconTone: 'amber',
      extra: `<span class="dash-total-badge">未来 <b>${ui.formatNumber(total)}</b> 项</span>`,
      linkPath: '/tasks',
      linkText: '任务管理',
      body
    });
  }

  /* ------------------------------------------------------------------ */
  /* Lists: follow-ups / due customers / new customers                  */
  /* ------------------------------------------------------------------ */
  function recentFollowupsHtml(data) {
    const rows = data.recent_followups || [];
    const body = rows.length
      ? `<div class="dash-list">${rows.map((f) => `<a class="dash-list-item" ${navigateLink(customerHref(f.customer_id))}>
          ${ui.avatar(f.user_name || '—', 30)}
          <span class="dash-list-main">
            <span class="dash-list-title">${esc(f.company_name || '—')}</span>
            <span class="dash-list-sub">
              <span>${esc(f.user_name || '—')}</span>
              <span class="dash-method">${esc(f.method || '跟进')}</span>
              <span>${esc(ui.formatRelative(f.follow_time))}</span>
            </span>
            <span class="dash-follow-content">${esc(f.content || f.feedback || '—')}</span>
          </span>
          <span class="dash-list-extra">${esc(ui.formatDate(f.follow_time))}</span>
        </a>`).join('')}</div>`
      : miniEmpty('followup', '暂无跟进记录');
    return card({
      title: '最近跟进记录',
      icon: 'followup',
      linkPath: '/followups',
      linkText: '跟进记录',
      body
    });
  }

  function dueCustomersHtml(data) {
    const rows = data.due_customers || [];
    const body = rows.length
      ? `<div class="dash-list">${rows.map((c) => {
        const late = isOverdueTime(c.next_follow_at);
        return `<a class="dash-list-item" ${navigateLink(customerHref(c.id))}>
          <span class="dash-list-main">
            <span class="dash-list-title">${esc(c.company_name || '—')}${ui.stageBadge(c.stage)}</span>
            <span class="dash-list-sub">
              ${ui.typeBadge(c.customer_type)}
              <span class="${late ? 'dash-due' : ''}">${ui.icon('calendar', 12)}${esc(ui.formatDateTime(c.next_follow_at))}${late ? ' · 已逾期' : ''}</span>
            </span>
          </span>
          <span class="dash-list-extra">${esc(c.owner_name || '—')}</span>
        </a>`;
      }).join('')}</div>`
      : miniEmpty('clock', '暂无待跟进客户');
    return card({
      title: '待跟进客户',
      icon: 'clock',
      iconTone: 'amber',
      linkPath: '/customers?follow=pending',
      linkText: '查看全部',
      body
    });
  }

  function recentCustomersHtml(data) {
    const rows = data.recent_customers || [];
    const body = rows.length
      ? `<div class="dash-list">${rows.map((c) => `<a class="dash-list-item" ${navigateLink(customerHref(c.id))}>
          ${ui.avatar(c.company_name || '—', 30)}
          <span class="dash-list-main">
            <span class="dash-list-title">${esc(c.company_name || '—')}</span>
            <span class="dash-list-sub">
              ${ui.typeBadge(c.customer_type)}
              <span>${esc(c.code || '')}</span>
              <span>${esc(ui.formatRelative(c.created_at))}</span>
            </span>
          </span>
          <span class="dash-list-extra">${ui.stageBadge(c.stage)}</span>
        </a>`).join('')}</div>`
      : miniEmpty('customers', '暂无新增客户');
    return card({
      title: '最近新增客户',
      icon: 'customers',
      linkPath: '/customers',
      linkText: '客户列表',
      body
    });
  }

  /* ------------------------------------------------------------------ */
  /* Company overview (admin only)                                      */
  /* ------------------------------------------------------------------ */
  function teamSummaryHtml(data) {
    const team = data.team_summary;
    const user = CRM.store.user || {};
    if (!team || user.role !== 'admin') return '';

    const items = [
      { label: '启用账号', value: team.members, icon: 'team', unit: '个' },
      { label: '客户总数', value: team.customers, icon: 'customers', unit: '家' },
      { label: '本月新增', value: team.month_new, icon: 'trending', unit: '家' },
      { label: '本月跟进', value: team.month_followups, icon: 'followup', unit: '次' },
      { label: '今日任务', value: team.today_tasks, icon: 'calendar', unit: '项' },
      { label: '逾期任务', value: team.overdue_tasks, icon: 'alert', unit: '项', alert: num(team.overdue_tasks) > 0 },
      { label: '逾期客户', value: team.overdue, icon: 'clock', unit: '家', alert: num(team.overdue) > 0 }
    ];
    const breakdown = data.team_breakdown || [];
    const breakdownHtml = breakdown.length
      ? `<div class="dash-team-breakdown">
          <div class="dash-team-breakdown-head"><span>团队</span><span>业务账户</span><span>客户</span><span>已合作</span><span>逾期任务</span></div>
          ${breakdown.map((t) => `<a class="dash-team-breakdown-row" ${navigateLink('/customers?team_id=' + t.id)}>
            <span class="dash-team-breakdown-name">${ui.icon('team', 13)}${esc(t.name)}</span>
            <span>${ui.formatNumber(t.members)}</span>
            <span>${ui.formatNumber(t.customers)}</span>
            <span>${ui.formatNumber(t.cooperating)}</span>
            <span class="${num(t.overdue_tasks) ? 'is-alert' : ''}">${ui.formatNumber(t.overdue_tasks)}</span>
          </a>`).join('')}
        </div>`
      : '';

    return `<section class="card dash-team-card">
      <div class="dash-card-head">
        <div class="dash-card-title">
          <span class="dash-title-icon teal">${ui.icon('shield', 15)}</span>
          全公司概览
          <span class="badge badge-purple">管理员视角</span>
        </div>
        <div class="dash-team-nav">
          <a class="dash-link" ${navigateLink('/accounts')}>账号管理${ui.icon('chevronRight', 13)}</a>
          <a class="dash-link" ${navigateLink('/reports')}>数据报表${ui.icon('chevronRight', 13)}</a>
        </div>
      </div>
      <div class="card-body">
        <div class="dash-team-grid">${items.map((item) => `<div class="dash-team-item${item.alert ? ' alert' : ''}">
          <div class="dash-team-item-label">${ui.icon(item.icon, 13)}${esc(item.label)}</div>
          <div class="dash-team-item-value">${ui.formatNumber(item.value)}<small>${esc(item.unit || '')}</small></div>
        </div>`).join('')}</div>
        ${breakdownHtml}
      </div>
    </section>`;
  }

  /* ------------------------------------------------------------------ */
  /* Loading / error states                                             */
  /* ------------------------------------------------------------------ */
  function skeletonCard(lineCount) {
    return `<div class="card dash-skeleton-card">
      <div class="dash-card-head"><div class="skeleton skeleton-line w35"></div></div>
      <div class="card-body">${ui.skeleton(lineCount)}</div>
    </div>`;
  }

  function loadingHtml() {
    const statSkeletons = Array.from({ length: 8 }, () => `<div class="stat-card">
      <div class="skeleton skeleton-avatar"></div>
      <div class="stat-main">
        <div class="skeleton skeleton-line w50" style="height:18px"></div>
        <div class="skeleton skeleton-line w60" style="margin-top:9px"></div>
      </div>
    </div>`).join('');
    return `<div class="page dash-page dash-skeleton">
      <div class="dash-hero dash-hero--skeleton">
        <div class="dash-skeleton-hero-lines">
          <div class="skeleton skeleton-line"></div>
          <div class="skeleton skeleton-line w80"></div>
          <div class="skeleton skeleton-line w60"></div>
        </div>
      </div>
      <div class="dash-stats">${statSkeletons}</div>
      <div class="dash-mid">${skeletonCard(4)}${skeletonCard(4)}</div>
      <div class="grid grid-2">${skeletonCard(3)}${skeletonCard(3)}</div>
      <div class="dash-lists">${skeletonCard(3)}${skeletonCard(3)}${skeletonCard(3)}</div>
    </div>`;
  }

  function errorHtml(err) {
    return `<div class="page">
      <div class="page-error">
        <div class="page-error-icon">${ui.icon('alertCircle', 32)}</div>
        <h2>工作台加载失败</h2>
        <p>${esc((err && err.message) || '请检查网络或稍后重试')}</p>
        <button class="btn btn-primary" type="button" data-dash-retry>重新加载</button>
      </div>
    </div>`;
  }

  /* ------------------------------------------------------------------ */
  /* Render & bind                                                      */
  /* ------------------------------------------------------------------ */
  function dashboardHtml(data) {
    return `<div class="page dash-page">
      ${heroHtml(data)}
      ${statsHtml(data)}
      <div class="dash-mid">${stageHtml(data)}${todayTasksHtml(data)}</div>
      <div class="grid grid-2">${overdueTasksHtml(data)}${upcomingTasksHtml(data)}</div>
      <div class="dash-lists">${recentFollowupsHtml(data)}${dueCustomersHtml(data)}${recentCustomersHtml(data)}</div>
      ${teamSummaryHtml(data)}
    </div>`;
  }

  function bindNavigate(root) {
    root.querySelectorAll('[data-go]').forEach((el) => {
      el.addEventListener('click', (event) => {
        if (event.defaultPrevented || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
        if (typeof event.button === 'number' && event.button !== 0) return;
        event.preventDefault();
        CRM.router.go(el.dataset.go);
      });
    });
  }

  function bindStageBars(root) {
    const bars = root.querySelectorAll('.dash-stage-bar');
    if (!bars.length) return;
    requestAnimationFrame(() => {
      bars.forEach((bar) => {
        bar.style.width = `${Number(bar.dataset.width) || 0}%`;
      });
    });
  }

  function bindTaskComplete(root) {
    root.querySelectorAll('[data-complete-task]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        if (btn.disabled) return;
        const taskId = btn.dataset.completeTask;
        btn.disabled = true;
        btn.classList.add('done');
        try {
          await api.post(`/api/tasks/${taskId}/complete`);
          ui.toast('任务已完成');
          if (CRM.app && typeof CRM.app.refreshTaskBadge === 'function') CRM.app.refreshTaskBadge();
          await load(root);
        } catch (err) {
          btn.disabled = false;
          btn.classList.remove('done');
          ui.notifyError(err);
        }
      });
    });
  }

  function bind(root) {
    bindNavigate(root);
    bindStageBars(root);
    bindTaskComplete(root);
  }

  function render(container, data) {
    container.innerHTML = dashboardHtml(data);
    bind(container);
  }

  /* ------------------------------------------------------------------ */
  /* Data loading                                                       */
  /* ------------------------------------------------------------------ */
  let cache = null;
  let requestToken = 0;

  async function load(container) {
    const token = ++requestToken;
    if (!cache) container.innerHTML = loadingHtml();
    try {
      const data = await api.get(DASHBOARD_ENDPOINT);
      if (token !== requestToken) return;
      cache = data;
      render(container, data);
    } catch (err) {
      if (token !== requestToken) return;
      if (!cache) {
        container.innerHTML = errorHtml(err);
        const retry = container.querySelector('[data-dash-retry]');
        if (retry) retry.addEventListener('click', () => load(container));
      }
      ui.notifyError(err);
    }
  }

  /* ------------------------------------------------------------------ */
  /* Page registration                                                  */
  /* ------------------------------------------------------------------ */
  CRM.pages.dashboard = {
    title: '工作台',
    subtitle: '掌握今天的客户跟进与任务',
    async render(container) {
      cache = null;
      await load(container);
    }
  };
})();
