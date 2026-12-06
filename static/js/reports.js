/* 国际物流CRM · reports.js
 * #/reports 数据报表：日期范围 / 团队 / 业务账户筛选、汇总指标卡、
 * 业务账户明细表（前端排序）、客户开发趋势、阶段分布、跟进方式分布、指标口径说明、打印。
 * 数据全部来自 /api/reports：业务账户仅本人一行，管理员可看全公司并按团队 / 业务账户筛选。
 */
(function () {
  'use strict';

  const esc = (v) => CRM.ui.esc(v === null || v === undefined ? '' : v);
  const num = (v) => CRM.ui.formatNumber(Number(v) || 0);
  const icon = (name, size) => CRM.ui.icon(name, size);
  const isAdmin = () => CRM.store.user && CRM.store.user.role === 'admin';
  const isStaff = () => CRM.store.user && CRM.store.user.role === 'staff';

  function pad(n) { return String(n).padStart(2, '0'); }
  function ymd(d) { return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`; }
  function todayStr() { return (CRM.store && CRM.store.today) || CRM.ui.todayStr(); }
  function addDaysStr(dateStr, delta) {
    const d = new Date(dateStr + 'T00:00:00');
    d.setDate(d.getDate() + Number(delta));
    return ymd(d);
  }
  function monthRange(offset) {
    const t = todayStr();
    const d = new Date(t + 'T00:00:00');
    const first = new Date(d.getFullYear(), d.getMonth() + offset, 1);
    if (offset === 0) return { from: ymd(first), to: t };
    const last = new Date(d.getFullYear(), d.getMonth() + offset + 1, 0);
    return { from: ymd(first), to: ymd(last) };
  }
  function rangeFor(key) {
    if (key === 'lastMonth') return monthRange(-1);
    if (key === 'last30') return { from: addDaysStr(todayStr(), -29), to: todayStr() };
    return monthRange(0);
  }

  const ROLE_BADGE = { admin: 'badge-purple', staff: 'badge-cyan' };
  const METHOD_COLORS = {
    '电话': '#2563eb', '微信': '#10b981', '邮件': '#8b5cf6', '陌拜': '#0ea5e9', '拜访': '#14b8a6',
    '展会': '#f97316', '面谈': '#f59e0b', '其他': '#94a3b8'
  };

  const METRIC_LABELS = {
    new_customers: '新增客户',
    followups: '有效跟进',
    pending: '待跟进',
    overdue: '逾期',
    cooperating: '已合作',
    developing: '未合作',
    at_risk: '合作预警',
    tasks: '任务'
  };
  const METRIC_ICONS = {
    new_customers: 'trending',
    followups: 'followup',
    pending: 'clock',
    overdue: 'alert',
    cooperating: 'checkCircle',
    developing: 'target',
    at_risk: 'alert',
    tasks: 'check'
  };

  const COLUMNS = [
    { key: 'name', label: '姓名', type: 'text' },
    { key: 'team_name', label: '团队', type: 'text' },
    { key: 'role_label', label: '角色', type: 'text' },
    { key: 'customer_total', label: '客户总数', type: 'num' },
    { key: 'direct_count', label: '直客', type: 'num' },
    { key: 'peer_count', label: '同行', type: 'num' },
    { key: 'cooperating_count', label: '已合作', type: 'num' },
    { key: 'developing_count', label: '未合作', type: 'num' },
    { key: 'at_risk_count', label: '合作预警', type: 'num' },
    { key: 'new_customers', label: '新增', type: 'num' },
    { key: 'followup_count', label: '有效跟进', type: 'num' },
    { key: 'pending_customers', label: '待跟进', type: 'num' },
    { key: 'overdue_customers', label: '逾期', type: 'num' },
    { key: 'task_total', label: '任务总数', type: 'num' },
    { key: 'task_done', label: '已完成', type: 'num' },
    { key: 'task_completion_rate', label: '任务完成率', type: 'num' }
  ];

  /* ------------------------------------------------------------------ */
  /* 页头 / 外壳                                                        */
  /* ------------------------------------------------------------------ */
  function headerHTML() {
    const actions = [
      `<button type="button" class="btn btn-secondary" id="rpt-print-btn">${icon('print', 16)}<span>打印报表</span></button>`,
      `<button type="button" class="btn btn-ghost" id="rpt-refresh-btn">${icon('refresh', 15)}<span>刷新</span></button>`
    ];
    return CRM.ui.pageHeader({
      title: '数据报表',
      subtitle: '客户开发、跟进与任务完成情况的多维统计，指标口径统一可追溯',
      actions: actions.join('')
    });
  }

  function filterHTML(state) {
    const teamSelect = isAdmin()
      ? `<label class="rpt-filter-label" for="rpt-team">团队</label>
         <select class="select" id="rpt-team">
           <option value="">全部团队</option>
           ${state.teams.map((t) => `<option value="${t.id}"${String(state.teamId) === String(t.id) ? ' selected' : ''}>${esc(t.name)}</option>`).join('')}
         </select>`
      : '';
    const userSelect = isAdmin()
      ? `<label class="rpt-filter-label" for="rpt-user">业务账户</label>
         <select class="select" id="rpt-user">${userOptionsHTML(state)}</select>`
      : '';
    const staffNote = !isAdmin()
      ? `<span class="rpt-scope-tip">${icon('lock', 13)} 业务账户仅可查看本人数据</span>`
      : '';
    return `<div class="rpt-filter-card rpt-no-print">
      <div class="rpt-filter-row">
        <span class="rpt-filter-label">日期范围</span>
        <div class="rpt-range-chips" id="rpt-range-chips">
          <button type="button" class="rpt-range-chip${state.rangeKey === 'month' ? ' is-active' : ''}" data-range="month">本月</button>
          <button type="button" class="rpt-range-chip${state.rangeKey === 'lastMonth' ? ' is-active' : ''}" data-range="lastMonth">上月</button>
          <button type="button" class="rpt-range-chip${state.rangeKey === 'last30' ? ' is-active' : ''}" data-range="last30">近 30 天</button>
          <button type="button" class="rpt-range-chip${state.rangeKey === 'custom' ? ' is-active' : ''}" data-range="custom">自定义</button>
        </div>
        <div class="rpt-custom-range" id="rpt-custom-range"${state.rangeKey === 'custom' ? '' : ' hidden'}>
          <input type="date" class="input" id="rpt-from" value="${esc(state.from)}" aria-label="开始日期">
          <span class="muted">至</span>
          <input type="date" class="input" id="rpt-to" value="${esc(state.to)}" aria-label="结束日期">
          <button type="button" class="btn btn-secondary btn-sm" id="rpt-apply-range">应用</button>
        </div>
      </div>
      <div class="rpt-filter-row">
        ${teamSelect}
        ${userSelect}
        ${staffNote}
        <span class="rpt-filter-spacer"></span>
        <span class="muted text-sm" id="rpt-filter-hint">${icon('filter', 13)} 切换筛选条件后自动刷新数据</span>
      </div>
    </div>`;
  }

  function userOptionsHTML(state) {
    const label = '全部业务账户';
    const options = state.options.filter((u) => {
      if (u.role !== 'staff') return false;
      if (state.teamId && String(u.team_id) !== String(state.teamId)) return false;
      return true;
    });
    return `<option value="">${label}</option>` + options.map((u) =>
      `<option value="${u.id}"${String(state.userId) === String(u.id) ? ' selected' : ''}>${esc(u.name)}（${esc(u.role_label || u.username)}）</option>`
    ).join('');
  }

  /* ------------------------------------------------------------------ */
  /* 加载 / 渲染                                                        */
  /* ------------------------------------------------------------------ */
  async function loadReport(container, state) {
    const resultEl = container.querySelector('#rpt-result');
    if (resultEl) resultEl.innerHTML = CRM.ui.skeleton(4);
    const params = {
      from: state.from,
      to: state.to,
      team_id: isAdmin() ? (state.teamId || '') : '',
      user_id: isAdmin() ? (state.userId || '') : ''
    };
    try {
      const data = await CRM.api.get('/api/reports', params);
      state.data = data;
      renderResult(container, state);
    } catch (err) {
      state.data = null;
      const result = container.querySelector('#rpt-result');
      if (result) {
        result.innerHTML = `<div class="rpt-card"><div class="rpt-card-body">
          <div class="set-denied">
            <div class="set-denied-icon">${icon('lock', 26)}</div>
            <h3>无法查看该报表</h3>
            <p>${esc(err.message || '加载报表失败')}</p>
            <p class="muted text-sm">数据权限：业务账户仅可查看本人数据；管理员可查看全公司数据并按团队 / 业务账户筛选。</p>
            <button type="button" class="btn btn-primary btn-sm" id="rpt-error-retry">重新加载</button>
          </div></div></div>`;
        const retry = result.querySelector('#rpt-error-retry');
        if (retry) retry.addEventListener('click', () => loadReport(container, state));
      }
      if (!err || err.status !== 401) CRM.ui.notifyError(err);
    }
  }

  function scopeText(state) {
    const d = state.data || {};
    const f = d.filters || {};
    const user = CRM.store.user;
    let scope;
    if (isStaff()) scope = `个人数据（仅本人 · ${user.name || ''}）`;
    else if (f.team_id || state.teamId) {
      const team = state.teams.find((t) => String(t.id) === String(f.team_id || state.teamId));
      scope = team ? `团队：${team.name}` : '指定团队';
    } else scope = '全公司（管理员）';
    if (f.user_id || state.userId) {
      const u = state.options.find((x) => String(x.id) === String(f.user_id || state.userId));
      if (u) scope += ` · 业务账户：${u.name}`;
      else if (d.rows && d.rows.length === 1) scope += ` · 业务账户：${d.rows[0].name}`;
    }
    return scope;
  }

  function renderResult(container, state) {
    const data = state.data;
    if (!data) return;
    const f = data.filters || {};
    const summary = data.summary || {};
    const result = container.querySelector('#rpt-result');
    if (!result) return;

    const printHead = `<div class="rpt-print-head">
      <h1>国际物流CRM · 数据报表</h1>
      <p>${esc(scopeText(state))} ｜ 统计区间：${esc(f.from || state.from)} 至 ${esc(f.to || state.to)} ｜ 打印时间：${esc(CRM.ui.formatDateTime(new Date()))}</p>
    </div>`;

    const scopeLine = `<div class="rpt-scope">
      <span class="rpt-scope-item"><span class="rpt-scope-label">数据范围</span><span class="rpt-scope-value">${esc(scopeText(state))}</span></span>
      <span class="rpt-scope-item"><span class="rpt-scope-label">统计区间</span><span class="rpt-scope-value">${esc(f.from || state.from)} 至 ${esc(f.to || state.to)}</span></span>
      <span class="rpt-scope-item"><span class="rpt-scope-label">统计人数</span><span class="rpt-scope-value">${num((data.rows || []).length)} 人</span></span>
      <span class="rpt-scope-tip">${icon('shield', 13)} 指标口径见下方说明，越权请求由后端拒绝</span>
    </div>`;

    const summaryHTML = `<div class="rpt-summary">
      ${CRM.ui.statCard({ label: '客户总数', value: num(summary.customer_total), icon: 'customers', color: 'blue', foot: '当前负责人名下客户' })}
      ${CRM.ui.statCard({ label: '已合作', value: num(summary.cooperating_count), icon: 'checkCircle', color: 'green', foot: '合作状态为已合作' })}
      ${CRM.ui.statCard({ label: '未合作', value: num(summary.developing_count), icon: 'target', color: 'purple', foot: '仍在开发推进中' })}
      ${CRM.ui.statCard({ label: '合作预警', value: num(summary.at_risk_count), icon: 'alert', color: 'red', foot: '健康度为预警或流失风险' })}
      ${CRM.ui.statCard({ label: '直客', value: num(summary.direct_count), icon: 'briefcase', color: 'cyan', foot: '客户性质为直客' })}
      ${CRM.ui.statCard({ label: '同行', value: num(summary.peer_count), icon: 'layers', color: 'purple', foot: '客户性质为同行' })}
      ${CRM.ui.statCard({ label: '新增客户', value: num(summary.new_customers), icon: 'trending', color: 'green', foot: '创建时间在区间内' })}
      ${CRM.ui.statCard({ label: '有效跟进', value: num(summary.followup_count), icon: 'followup', color: 'green', foot: '区间内跟进记录条数' })}
      ${CRM.ui.statCard({ label: '待跟进', value: num(summary.pending_customers), icon: 'clock', color: 'amber', foot: '下次跟进时间在今天及以后' })}
      ${CRM.ui.statCard({ label: '逾期客户', value: num(summary.overdue_customers), icon: 'alert', color: 'red', foot: '下次跟进时间早于今天' })}
      ${CRM.ui.statCard({ label: '任务完成率', value: (Number(summary.task_completion_rate) || 0) + '%', icon: 'check', color: 'blue', foot: `已完成 ${num(summary.task_done)} / 任务 ${num(summary.task_total)}` })}
    </div>`;

    const charts = `<div class="rpt-grid-2">
      <div class="rpt-card">${renderTrendCard(data)}</div>
      <div class="rpt-card">${renderStageCard(data)}</div>
    </div>
    <div class="rpt-card">${renderMethodCard(data)}</div>`;

    const tableCard = `<div class="rpt-card" id="rpt-table-card">
      <div class="rpt-card-head">
        <div class="rpt-card-title">${icon('customers', 17)}业务账户明细</div>
        <span class="rpt-card-sub">共 ${num((data.rows || []).length)} 人 · 点击表头可排序</span>
      </div>
      <div class="rpt-table-wrap">${tableHTML(state)}</div>
    </div>`;

    const notesHTML = renderNotes(data.metric_notes || {});

    result.innerHTML = printHead + scopeLine + summaryHTML + charts + tableCard + notesHTML;
    bindTableSort(container, state);
  }

  /* ------------------------------------------------------------------ */
  /* 趋势图                                                             */
  /* ------------------------------------------------------------------ */
  function bucketLabel(bucket, granularity) {
    if (!bucket) return '';
    if (granularity === 'month') {
      const parts = String(bucket).split('-');
      return parts.length >= 2 ? `${Number(parts[1])}月` : bucket;
    }
    const parts = String(bucket).split('-');
    return parts.length >= 3 ? `${Number(parts[1])}/${Number(parts[2])}` : bucket;
  }

  function renderTrendCard(data) {
    const trend = data.trend || [];
    const granularity = data.trend_granularity || 'day';
    const totalNew = trend.reduce((s, t) => s + (Number(t.new_customers) || 0), 0);
    const totalFollow = trend.reduce((s, t) => s + (Number(t.followups) || 0), 0);
    if (!trend.length) {
      return `<div class="rpt-card-head"><div class="rpt-card-title">${icon('trending', 17)}客户开发趋势</div></div>
        <div class="rpt-card-body"><div class="rpt-empty">所选范围内暂无趋势数据</div></div>`;
    }
    const maxValue = Math.max(1, ...trend.map((t) => Math.max(Number(t.new_customers) || 0, Number(t.followups) || 0)));
    const yLabels = [1, 0.75, 0.5, 0.25, 0].map((f) => Math.round(maxValue * f));
    // 横轴标签均匀取点，避免过多标签互相覆盖
    const labelCount = Math.min(8, trend.length);
    const labelIdx = new Set();
    for (let k = 0; k < labelCount; k++) {
      labelIdx.add(labelCount === 1 ? 0 : Math.round((k * (trend.length - 1)) / (labelCount - 1)));
    }

    // 柱体和横轴标签分开两个 flex 容器，保证对齐
    const colsHTML = trend.map((t) => {
      const n = Number(t.new_customers) || 0;
      const fo = Number(t.followups) || 0;
      const nh = Math.round((n / maxValue) * 100);
      const fh = Math.round((fo / maxValue) * 100);
      return `<div class="rpt-trend-col" title="${esc(t.bucket)}：新增客户 ${n}，有效跟进 ${fo}">
        <div class="rpt-trend-bars">
          <span class="rpt-bar is-new${n ? '' : ' is-zero'}" style="height:${n ? nh : 2}%"></span>
          <span class="rpt-bar is-follow${fo ? '' : ' is-zero'}" style="height:${fo ? fh : 2}%"></span>
        </div>
      </div>`;
    }).join('');
    const labelsHTML = trend.map((t, i) => {
      const showLabel = labelIdx.has(i);
      return `<div class="rpt-trend-xlabel">${showLabel ? `<span>${esc(bucketLabel(t.bucket, granularity))}</span>` : ''}</div>`;
    }).join('');

    return `<div class="rpt-card-head">
        <div class="rpt-card-title">${icon('trending', 17)}客户开发趋势</div>
        <span class="rpt-card-sub">${granularity === 'month' ? '按月统计' : '按天统计'}</span>
        <div class="rpt-legend">
          <span class="rpt-legend-item"><span class="rpt-legend-dot" style="background:#2563eb"></span>新增客户</span>
          <span class="rpt-legend-item"><span class="rpt-legend-dot" style="background:#059669"></span>有效跟进</span>
        </div>
      </div>
      <div class="rpt-card-body">
        <div class="rpt-trend">
          <div class="rpt-trend-yaxis">${yLabels.map((v) => `<span>${num(v)}</span>`).join('')}</div>
          <div class="rpt-trend-plot">
            <div class="rpt-trend-cols">${colsHTML}</div>
          </div>
          <div class="rpt-trend-labels">${labelsHTML}</div>
        </div>
        <div class="rpt-trend-summary">
          <span>区间新增客户：<strong>${num(totalNew)}</strong> 个</span>
          <span>区间有效跟进：<strong>${num(totalFollow)}</strong> 条</span>
          <span>数据点：${num(trend.length)} 个${granularity === 'month' ? '月' : '天'}</span>
        </div>
      </div>`;
  }

  /* ------------------------------------------------------------------ */
  /* 阶段分布 / 跟进方式分布                                            */
  /* ------------------------------------------------------------------ */
  function renderStageCard(data) {
    const rows = data.stage_distribution || [];
    const total = rows.reduce((s, r) => s + (Number(r.count) || 0), 0);
    const colors = CRM.ui.STAGE_COLOR || {};
    const body = total === 0
      ? '<div class="rpt-empty">所选范围内暂无客户阶段数据</div>'
      : `<div class="rpt-dist">${rows.map((r) => {
        const count = Number(r.count) || 0;
        const pct = total ? Math.round((count * 1000) / total) / 10 : 0;
        const width = total ? Math.max(count ? 2 : 0, Math.round((count / total) * 100)) : 0;
        return `<div class="rpt-dist-row">
          <span class="rpt-dist-label"><span class="rpt-dist-dot" style="background:${colors[r.stage] || '#94a3b8'}"></span>${esc(r.stage)}</span>
          <span class="rpt-dist-track"><span class="rpt-dist-fill" style="width:${width}%;background:${colors[r.stage] || '#94a3b8'}"></span></span>
          <span class="rpt-dist-value"><strong>${num(count)}</strong> · ${pct}%</span>
        </div>`;
      }).join('')}</div>`;
    return `<div class="rpt-card-head">
        <div class="rpt-card-title">${icon('layers', 17)}客户阶段分布</div>
        <span class="rpt-card-sub">共 ${num(total)} 个客户</span>
      </div>
      <div class="rpt-card-body">${body}</div>`;
  }

  function renderMethodCard(data) {
    const rows = data.method_distribution || [];
    const total = rows.reduce((s, r) => s + (Number(r.count) || 0), 0);
    const body = total === 0
      ? '<div class="rpt-empty">所选范围内暂无跟进记录</div>'
      : `<div class="rpt-dist">${rows.map((r) => {
        const count = Number(r.count) || 0;
        const pct = total ? Math.round((count * 1000) / total) / 10 : 0;
        const width = total ? Math.max(count ? 2 : 0, Math.round((count / total) * 100)) : 0;
        const color = METHOD_COLORS[r.method] || '#94a3b8';
        return `<div class="rpt-dist-row">
          <span class="rpt-dist-label"><span class="rpt-dist-dot" style="background:${color}"></span>${esc(r.method)}</span>
          <span class="rpt-dist-track"><span class="rpt-dist-fill" style="width:${width}%;background:${color}"></span></span>
          <span class="rpt-dist-value"><strong>${num(count)}</strong> · ${pct}%</span>
        </div>`;
      }).join('')}</div>`;
    return `<div class="rpt-card-head">
        <div class="rpt-card-title">${icon('chat', 17)}跟进方式分布</div>
        <span class="rpt-card-sub">区间内共 ${num(total)} 条有效跟进</span>
      </div>
      <div class="rpt-card-body">${body}</div>`;
  }

  /* ------------------------------------------------------------------ */
  /* 明细表 + 前端排序                                                  */
  /* ------------------------------------------------------------------ */
  function sortedRows(state) {
    const rows = ((state.data && state.data.rows) || []).slice();
    if (!state.sortKey) return rows;
    const dir = state.sortDir === 'asc' ? 1 : -1;
    const type = (COLUMNS.find((c) => c.key === state.sortKey) || {}).type;
    return rows.sort((a, b) => {
      const va = a[state.sortKey];
      const vb = b[state.sortKey];
      if (type === 'text') {
        return String(va || '').localeCompare(String(vb || ''), 'zh-Hans-CN') * dir;
      }
      return ((Number(va) || 0) - (Number(vb) || 0)) * dir;
    });
  }

  function rateCell(rate) {
    const value = Number(rate) || 0;
    const cls = value >= 80 ? '' : value >= 50 ? ' warn' : ' bad';
    return `<span class="rpt-rate${cls}"><span class="rpt-rate-bar"><span style="width:${Math.max(0, Math.min(100, value))}%"></span></span><span>${value}%</span></span>`;
  }

  function tableHTML(state) {
    const rows = sortedRows(state);
    const summary = (state.data && state.data.summary) || {};
    if (!rows.length) {
      return `<div class="rpt-empty" style="padding:34px 10px">${icon('inbox', 28)}<div style="margin-top:8px">当前筛选条件下没有业务账户数据</div></div>`;
    }
    const head = COLUMNS.map((col) => {
      const active = state.sortKey === col.key;
      const ind = active ? (state.sortDir === 'asc' ? '▲' : '▼') : '↕';
      return `<th class="${col.type === 'num' ? 'cell-num' : ''} is-sortable" data-sort-key="${col.key}" tabindex="0" role="button"
        aria-sort="${active ? (state.sortDir === 'asc' ? 'ascending' : 'descending') : 'none'}"
        title="点击按${esc(col.label)}排序">
        <span class="rpt-th-label">${esc(col.label)}</span><span class="rpt-sort-ind${active ? ' is-active' : ''}">${ind}</span>
      </th>`;
    }).join('');
    const body = rows.map((r) => {
      const roleCls = ROLE_BADGE[r.role] || 'badge-gray';
      return `<tr>
        <td><div class="rpt-user-cell">${CRM.ui.avatar(r.name, 30)}
          <div class="rpt-user-main">
            <span class="rpt-user-name">${esc(r.name)}${r.status !== 'active' ? ' <span class="badge badge-gray">已停用</span>' : ''}</span>
            <span class="rpt-user-sub">@${esc(r.username)}</span>
          </div></div></td>
        <td>${esc(r.team_name || '—')}</td>
        <td><span class="badge ${roleCls}">${esc(r.role_label || r.role)}</span></td>
        <td class="cell-num">${num(r.customer_total)}</td>
        <td class="cell-num">${num(r.direct_count)}</td>
        <td class="cell-num">${num(r.peer_count)}</td>
        <td class="cell-num">${num(r.cooperating_count)}</td>
        <td class="cell-num">${num(r.developing_count)}</td>
        <td class="cell-num">${Number(r.at_risk_count) ? `<span class="team-overdue">${num(r.at_risk_count)}</span>` : '<span class="team-overdue-zero">0</span>'}</td>
        <td class="cell-num">${num(r.new_customers)}</td>
        <td class="cell-num">${num(r.followup_count)}</td>
        <td class="cell-num">${num(r.pending_customers)}</td>
        <td class="cell-num">${Number(r.overdue_customers) ? `<span class="team-overdue">${num(r.overdue_customers)}</span>` : '<span class="team-overdue-zero">0</span>'}</td>
        <td class="cell-num">${num(r.task_total)}</td>
        <td class="cell-num">${num(r.task_done)}</td>
        <td class="cell-num">${rateCell(r.task_completion_rate)}</td>
      </tr>`;
    }).join('');
    const foot = `<tr class="is-summary">
      <td>合计</td>
      <td>—</td>
      <td>—</td>
      <td class="cell-num">${num(summary.customer_total)}</td>
      <td class="cell-num">${num(summary.direct_count)}</td>
      <td class="cell-num">${num(summary.peer_count)}</td>
      <td class="cell-num">${num(summary.cooperating_count)}</td>
      <td class="cell-num">${num(summary.developing_count)}</td>
      <td class="cell-num">${num(summary.at_risk_count)}</td>
      <td class="cell-num">${num(summary.new_customers)}</td>
      <td class="cell-num">${num(summary.followup_count)}</td>
      <td class="cell-num">${num(summary.pending_customers)}</td>
      <td class="cell-num">${num(summary.overdue_customers)}</td>
      <td class="cell-num">${num(summary.task_total)}</td>
      <td class="cell-num">${num(summary.task_done)}</td>
      <td class="cell-num">${(Number(summary.task_completion_rate) || 0)}%</td>
    </tr>`;
    return `<table class="rpt-table">
      <thead><tr>${head}</tr></thead>
      <tbody>${body}</tbody>
      <tfoot>${foot}</tfoot>
    </table>`;
  }

  function bindTableSort(container, state) {
    const card = container.querySelector('#rpt-table-card');
    if (!card) return;
    card.querySelectorAll('th[data-sort-key]').forEach((th) => {
      const activate = () => {
        const key = th.dataset.sortKey;
        if (state.sortKey === key) {
          state.sortDir = state.sortDir === 'asc' ? 'desc' : 'asc';
        } else {
          state.sortKey = key;
          state.sortDir = key === 'name' || key === 'team_name' || key === 'role_label' ? 'asc' : 'desc';
        }
        card.querySelector('.rpt-table-wrap').innerHTML = tableHTML(state);
        bindTableSort(container, state);
      };
      th.addEventListener('click', activate);
      th.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); activate(); }
      });
    });
  }

  /* ------------------------------------------------------------------ */
  /* 指标口径                                                           */
  /* ------------------------------------------------------------------ */
  function renderNotes(notes) {
    const keys = Object.keys(notes || {});
    if (!keys.length) return '';
    return `<div class="rpt-card">
      <div class="rpt-card-head">
        <div class="rpt-card-title">${icon('shield', 17)}指标口径说明</div>
        <span class="rpt-card-sub">同一指标全系统统一口径，避免重复计算</span>
      </div>
      <div class="rpt-card-body">
        <div class="rpt-notes">${keys.map((key) => `
          <div class="rpt-note">
            <span class="rpt-note-key">${icon(METRIC_ICONS[key] || 'alertCircle', 14)} ${esc(METRIC_LABELS[key] || key)}</span>
            <span>${esc(notes[key])}</span>
          </div>`).join('')}</div>
      </div>
    </div>`;
  }

  /* ------------------------------------------------------------------ */
  /* 筛选交互                                                           */
  /* ------------------------------------------------------------------ */
  function bindFilters(container, state) {
    container.querySelectorAll('.rpt-range-chip').forEach((chip) => {
      chip.addEventListener('click', () => {
        const key = chip.dataset.range;
        state.rangeKey = key;
        container.querySelectorAll('.rpt-range-chip').forEach((c) => c.classList.toggle('is-active', c === chip));
        const custom = container.querySelector('#rpt-custom-range');
        if (custom) custom.hidden = key !== 'custom';
        if (key !== 'custom') {
          const range = rangeFor(key);
          state.from = range.from;
          state.to = range.to;
          const fromInput = container.querySelector('#rpt-from');
          const toInput = container.querySelector('#rpt-to');
          if (fromInput) fromInput.value = range.from;
          if (toInput) toInput.value = range.to;
          loadReport(container, state);
        }
      });
    });

    const applyBtn = container.querySelector('#rpt-apply-range');
    if (applyBtn) {
      applyBtn.addEventListener('click', () => {
        const from = (container.querySelector('#rpt-from').value || '').trim();
        const to = (container.querySelector('#rpt-to').value || '').trim();
        if (!from || !to) { CRM.ui.toast('请选择开始和结束日期', 'warning'); return; }
        if (from > to) { CRM.ui.toast('开始日期不能晚于结束日期', 'warning'); return; }
        state.rangeKey = 'custom';
        state.from = from;
        state.to = to;
        loadReport(container, state);
      });
    }

    const teamSelect = container.querySelector('#rpt-team');
    if (teamSelect) {
      teamSelect.addEventListener('change', () => {
        state.teamId = teamSelect.value;
        state.userId = '';
        const userSelect = container.querySelector('#rpt-user');
        if (userSelect) userSelect.innerHTML = userOptionsHTML(state);
        loadReport(container, state);
      });
    }

    const userSelect = container.querySelector('#rpt-user');
    if (userSelect) {
      userSelect.addEventListener('change', () => {
        state.userId = userSelect.value;
        loadReport(container, state);
      });
    }
  }

  /* ------------------------------------------------------------------ */
  /* 页面注册                                                           */
  /* ------------------------------------------------------------------ */
  CRM.pages.reports = {
    title: '数据报表',
    subtitle: '客户开发、跟进与任务完成情况的多维统计',
    async render(container, route) {
      const range = rangeFor('month');
      const state = {
        rangeKey: 'month',
        from: range.from,
        to: range.to,
        teamId: '',
        userId: '',
        teams: (CRM.store.meta && CRM.store.meta.teams) || [],
        options: [],
        data: null,
        sortKey: '',
        sortDir: 'desc'
      };
      container.innerHTML = headerHTML() +
        '<div class="rpt-body" id="rpt-body">' +
        '<div id="rpt-filter-slot"></div>' +
        '<div id="rpt-result">' + CRM.ui.skeleton(4) + '</div>' +
        '</div>';

      const printBtn = container.querySelector('#rpt-print-btn');
      if (printBtn) {
        printBtn.addEventListener('click', () => {
          if (!state.data) { CRM.ui.toast('报表数据尚未加载完成', 'warning'); return; }
          window.print();
        });
      }
      const refreshBtn = container.querySelector('#rpt-refresh-btn');
      if (refreshBtn) {
        refreshBtn.addEventListener('click', () => loadReport(container, state));
      }

      try {
        const data = await CRM.api.get('/api/users/options');
        state.options = (data.users || []).filter((u) => u.role === 'staff');
      } catch (err) {
        state.options = [];
      }

      const slot = container.querySelector('#rpt-filter-slot');
      if (slot) {
        slot.innerHTML = filterHTML(state);
        bindFilters(container, state);
      }
      await loadReport(container, state);
    }
  };
})();
