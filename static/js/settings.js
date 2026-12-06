/* 国际物流CRM · settings.js
 * #/settings 系统设置：
 *   团队分组 / 客户来源 / 字典与权限说明（管理员维护，业务账户只读）/
 *   操作日志 / 导入记录 / 回收站（管理员）/ 账号安全（所有账号）。
 * 账号与业务权限配置已独立到 #/accounts 账号管理页。
 */
(function () {
  'use strict';

  const esc = (v) => CRM.ui.esc(v === null || v === undefined ? '' : v);
  const num = (v) => CRM.ui.formatNumber(Number(v) || 0);
  const icon = (name, size) => CRM.ui.icon(name, size);
  const isAdmin = () => CRM.store.user && CRM.store.user.role === 'admin';

  const ROLE_LABELS = { admin: '管理员', staff: '业务账户' };
  const ROLE_BADGE = { admin: 'badge-purple', staff: 'badge-cyan' };
  const STATUS_BADGE = { active: '<span class="badge badge-green">启用</span>', disabled: '<span class="badge badge-gray">已停用</span>' };
  const ENTITY_LABELS = { customer: '客户', task: '任务', user: '用户', team: '团队', source: '客户来源', import: '导入记录' };
  const DETAIL_KEY_LABELS = {
    title: '标题', name: '名称', company: '公司', company_name: '公司', username: '账号',
    status: '状态', from: '原值', to: '新值', owner: '负责人', count: '数量',
    filename: '文件名', active: '启用', role: '角色', team_id: '团队', reason: '原因',
    due_at: '截止时间', stage: '阶段', success: '成功', skipped: '跳过', failed: '失败'
  };
  const ACTION_LABELS = {
    create_customer: '新增客户',
    update_customer: '编辑客户',
    delete_customer: '删除客户',
    restore_customer: '恢复客户',
    stage_change: '阶段变更',
    create_followup: '新增跟进',
    create_task: '新增任务',
    complete_task: '完成任务',
    update_task: '编辑任务',
    reopen_task: '重新打开任务',
    delete_task: '删除任务',
    transfer_customer: '客户转交',
    reclaim_customers: '离职客户回收',
    export_customers: '导出客户',
    import_customers: '导入客户',
    create_user: '新增用户',
    update_user: '编辑用户',
    delete_user: '停用删除用户',
    reset_password: '重置密码',
    change_password: '修改密码',
    create_team: '新增团队',
    update_team: '编辑团队',
    delete_team: '删除团队',
    create_source: '新增来源',
    update_source: '编辑来源',
    delete_source: '删除来源'
  };

  const TABS = [
    { key: 'teams', label: '团队分组', icon: 'team', admin: true },
    { key: 'sources', label: '客户来源', icon: 'globe', admin: true },
    { key: 'dict', label: '字典与权限', icon: 'layers' },
    { key: 'logs', label: '操作日志', icon: 'file', admin: true },
    { key: 'imports', label: '导入记录', icon: 'upload', admin: true },
    { key: 'recycle', label: '回收站', icon: 'trash', admin: true },
    { key: 'security', label: '账号安全', icon: 'shield' }
  ];

  const MATRIX = [
    { feature: '客户数据范围', admin: '全部客户：查看 / 新增 / 编辑 / 删除 / 转交 / 回收 / 恢复', staff: '仅本人负责客户：不可查看或操作其他业务账户的客户' },
    { feature: '客户操作', admin: '不受限制，可随时跨账号调整', staff: '由管理员逐项配置：新增 / 编辑 / 删除（回收站）/ 新增跟进 / 导入 / 导出' },
    { feature: '跟进记录', admin: '全部账号的跟进记录', staff: '仅本人负责客户的跟进记录' },
    { feature: '报价与出货', admin: '可维护全部客户的报价、订舱与出货记录', staff: '仅本人客户；由「编辑客户」权限控制增删改' },
    { feature: '任务管理', admin: '全部任务：创建 / 指派 / 编辑 / 完成 / 删除', staff: '仅本人任务；任务只能指派给本人' },
    { feature: '数据报表', admin: '全公司数据，可按团队 / 业务账户筛选', staff: '仅个人一行数据，不可按团队筛选' },
    { feature: '账号管理', admin: '新增 / 编辑 / 停用 / 删除业务账户，重置密码，配置权限', staff: '不可访问（接口返回 403）' },
    { feature: '系统设置', admin: '团队、来源、日志、导入记录、回收站全部可用', staff: '仅字典与权限说明、账号安全' }
  ];

  function option(value, label, selected, attrs) {
    return `<option value="${esc(value)}"${String(selected) === String(value) ? ' selected' : ''}${attrs || ''}>${esc(label)}</option>`;
  }

  function errorPane(err, retryId) {
    return `<div class="set-card"><div class="set-card-body">${CRM.ui.emptyState({
      icon: 'alertCircle',
      title: '数据加载失败',
      description: (err && err.message) || '请稍后重试',
      actionHtml: `<button type="button" class="btn btn-primary btn-sm" id="${retryId}">重新加载</button>`
    })}</div></div>`;
  }

  function tabsFor() {
    return TABS.filter((t) => isAdmin() || !t.admin);
  }

  function resolveTab(query) {
    const allowed = tabsFor();
    const requested = query && query.tab;
    if (requested && allowed.some((t) => t.key === requested)) return requested;
    return isAdmin() ? 'teams' : 'security';
  }

  /* ------------------------------------------------------------------ */
  /* 外壳                                                               */
  /* ------------------------------------------------------------------ */
  function pageHTML(state) {
    const user = CRM.store.user;
    const actions = isAdmin()
      ? `<a class="btn btn-ghost" href="#/accounts">${icon('shield', 16)}<span>账号与权限管理</span></a>`
      : '';
    const header = CRM.ui.pageHeader({
      title: '系统设置',
      subtitle: isAdmin()
        ? '维护团队分组、客户来源、字典与操作日志；账号与权限请前往账号管理'
        : '查看字典与本人权限，管理个人账号安全',
      actions
    });
    const notice = isAdmin() ? '' : `<div class="set-notice">
      <div class="set-notice-icon">${icon('shield', 17)}</div>
      <div>
        <strong>当前账号为「${esc(user.role_label || ROLE_LABELS[user.role] || user.role)}」，只能查看本人负责的客户</strong>
        账号管理、团队、客户来源、操作日志、导入记录与回收站仅管理员可用；你仍可查看本人权限与字典说明，并通过「账号安全」修改密码。所有权限均由后端逐接口校验，越权请求会被拒绝（403）。
      </div>
    </div>`;
    const tabs = tabsFor().map((t) => `<button type="button" class="set-tab${t.key === state.tab ? ' is-active' : ''}" role="tab" data-tab="${t.key}">
      ${icon(t.icon, 15)}<span>${t.label}</span>
    </button>`).join('');
    return header + `<div class="set-body">
      ${notice}
      <div class="set-tabs" role="tablist" aria-label="系统设置分区">${tabs}</div>
      <div class="set-content" id="set-content">${CRM.ui.skeleton(3)}</div>
    </div>`;
  }

  function activateTab(container, key) {
    container.querySelectorAll('.set-tab').forEach((btn) => btn.classList.toggle('is-active', btn.dataset.tab === key));
  }

  async function renderTab(container, state) {
    const content = container.querySelector('#set-content');
    if (!content) return;
    content.innerHTML = CRM.ui.skeleton(3);
    try {
      switch (state.tab) {
        case 'teams': return await renderTeamsTab(container, state, content);
        case 'sources': return await renderSourcesTab(container, state, content);
        case 'dict': return renderDictTab(container, state, content);
        case 'logs': return await renderLogsTab(container, state, content);
        case 'imports': return await renderImportsTab(container, state, content);
        case 'recycle': return await renderRecycleTab(container, state, content);
        case 'security': return renderSecurityTab(container, state, content);
        default: return renderDictTab(container, state, content);
      }
    } catch (err) {
      CRM.ui.notifyError(err);
      content.innerHTML = errorPane(err, 'set-pane-retry');
      const retry = content.querySelector('#set-pane-retry');
      if (retry) retry.addEventListener('click', () => renderTab(container, state));
    }
  }

  /* ================================================================== */
  /* 团队分组（管理员）                                                 */
  /* ================================================================== */
  async function renderTeamsTab(container, state, content) {
    const data = await CRM.api.get('/api/teams');
    state.teamList = data.teams || [];
    content.innerHTML = `<div class="set-toolbar">
      <div class="set-toolbar-left"><span class="set-card-sub">${icon('team', 14)} 团队仅用于分组与统计；团队下仍有成员或客户时不允许删除</span></div>
      <div class="set-toolbar-right"><button type="button" class="btn btn-primary" id="set-team-new">${icon('plus', 15)}<span>新增团队</span></button></div>
    </div>
    <div class="set-card" style="margin-top:12px">
      <div class="set-card-head"><div class="set-card-title">${icon('team', 16)}团队分组</div><span class="set-card-sub">共 ${num(state.teamList.length)} 个团队</span></div>
      <div class="set-table-wrap">${teamsTableHTML(state.teamList)}</div>
    </div>`;
    bindTeamsTab(container, state);
  }

  function teamsTableHTML(teams) {
    if (!teams.length) {
      return `<div class="set-card-body">${CRM.ui.emptyState({ icon: 'team', title: '暂无团队', description: '点击“新增团队”创建第一个团队。' })}</div>`;
    }
    return `<table class="set-table">
      <thead><tr><th>团队名称</th><th>负责人</th><th class="cell-num">成员数</th><th class="cell-num">客户数</th><th>团队说明</th><th>创建时间</th><th>操作</th></tr></thead>
      <tbody>${teams.map((t) => `
        <tr>
          <td><div class="set-user-name">${esc(t.name)}</div></td>
          <td>${esc(t.leader_name || '未指定')}</td>
          <td class="cell-num">${num(t.member_count)}</td>
          <td class="cell-num">${num(t.customer_count)}</td>
          <td class="set-muted-cell" title="${esc(t.description || '')}">${esc(t.description || '—')}</td>
          <td><span class="team-last-login">${esc(CRM.ui.formatDate(t.created_at))}</span></td>
          <td class="cell-actions"><div class="set-actions">
            <a class="set-action-link" href="#/customers?team_id=${t.id}">查看客户</a>
            <button type="button" class="set-action-link" data-team-edit="${t.id}">编辑</button>
            <button type="button" class="set-action-link danger" data-team-delete="${t.id}">删除</button>
          </div></td>
        </tr>`).join('')}</tbody>
    </table>`;
  }

  function bindTeamsTab(container, state) {
    const newBtn = container.querySelector('#set-team-new');
    if (newBtn) newBtn.addEventListener('click', () => openTeamForm(container, state, null));
    container.querySelectorAll('[data-team-edit]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const team = (state.teamList || []).find((t) => t.id === Number(btn.dataset.teamEdit));
        if (team) openTeamForm(container, state, team);
      });
    });
    container.querySelectorAll('[data-team-delete]').forEach((btn) => {
      btn.addEventListener('click', () => deleteTeam(container, state, Number(btn.dataset.teamDelete)));
    });
  }

  async function openTeamForm(container, state, team) {
    if (!isAdmin()) return;
    const isEdit = !!team;
    let leaders = [];
    if (isEdit) {
      try {
        const data = await CRM.api.get('/api/teams/' + team.id + '/members');
        leaders = (data.members || []).filter((m) => m.status === 'active');
      } catch (err) { leaders = []; }
    } else {
      try {
        const data = await CRM.api.get('/api/users/options');
        leaders = (data.users || []).filter((u) => u.status === 'active' && u.role !== 'admin');
      } catch (err) { leaders = []; }
    }
    const leaderOptions = leaders.map((m) => option(m.id, `${m.name}${m.role_label ? '（' + m.role_label + '）' : ''}`, isEdit ? team.leader_id : '')).join('');
    const body = `<form id="set-team-form" class="set-form" autocomplete="off">
      <div class="form-field"><label class="form-label">团队名称 <span class="req">*</span></label><input class="input" name="name" required maxlength="50" value="${esc(isEdit ? team.name : '')}" placeholder="例如：美西销售一组"></div>
      <div class="form-field"><label class="form-label">负责人</label><select class="select" name="leader_id">${option('', '暂不指定', isEdit ? (team.leader_id || '') : '')}${leaderOptions}</select><div class="form-hint">${isEdit ? '负责人必须是本团队启用成员' : '创建后该负责人会被加入新团队'}</div></div>
      <div class="form-field full"><label class="form-label">团队说明</label><textarea class="textarea" name="description" maxlength="500" rows="3" placeholder="负责的航线、口岸或客户性质">${esc(isEdit ? (team.description || '') : '')}</textarea></div>
    </form>`;
    const footer = `<button type="button" class="btn btn-secondary" data-cancel>取消</button>
      <button type="button" class="btn btn-primary" data-save>${isEdit ? '保存修改' : '创建团队'}</button>`;
    return CRM.ui.modal({
      title: isEdit ? '编辑团队' : '新增团队',
      subtitle: isEdit ? team.name : '创建团队并指派负责人',
      size: 'md',
      body,
      footer,
      onMount: (el, close) => {
        const form = el.querySelector('#set-team-form');
        el.querySelector('[data-cancel]').addEventListener('click', close);
        el.querySelector('[data-save]').addEventListener('click', async () => {
          const d = CRM.ui.formToObject(form);
          if (!d.name) { CRM.ui.fieldError(form, '请填写团队名称'); return; }
          const payload = { name: d.name, description: d.description || '', leader_id: d.leader_id ? Number(d.leader_id) : null };
          const btn = el.querySelector('[data-save]');
          btn.disabled = true;
          try {
            if (isEdit) await CRM.api.put('/api/teams/' + team.id, payload);
            else await CRM.api.post('/api/teams', payload);
            CRM.ui.toast(isEdit ? '团队信息已更新' : '团队已创建', 'success');
            close();
            CRM.api.get('/api/meta').then((m) => { CRM.store.meta = m; }).catch(() => {});
            await renderTeamsTab(container, state, container.querySelector('#set-content'));
          } catch (err) {
            CRM.ui.notifyError(err);
            CRM.ui.fieldError(form, err.message || '保存失败');
            btn.disabled = false;
          }
        });
        form.addEventListener('submit', (e) => e.preventDefault());
      }
    });
  }

  async function deleteTeam(container, state, teamId) {
    const team = (state.teamList || []).find((t) => t.id === teamId);
    if (!team) return;
    const ok = await CRM.ui.confirm({
      title: '删除团队',
      message: `确认删除团队「${team.name}」？`,
      detail: '只有团队下没有成员和客户时才允许删除。删除后历史数据保留。',
      confirmText: '删除团队',
      danger: true
    });
    if (!ok) return;
    try {
      await CRM.api.del('/api/teams/' + teamId);
      CRM.ui.toast('团队已删除', 'success');
      CRM.api.get('/api/meta').then((m) => { CRM.store.meta = m; }).catch(() => {});
      await renderTeamsTab(container, state, container.querySelector('#set-content'));
    } catch (err) {
      CRM.ui.notifyError(err);
    }
  }

  /* ================================================================== */
  /* 客户来源（管理员）                                                 */
  /* ================================================================== */
  async function renderSourcesTab(container, state, content) {
    const data = await CRM.api.get('/api/sources');
    state.sourceList = data.sources || [];
    content.innerHTML = `<div class="set-toolbar">
      <div class="set-toolbar-left"><span class="set-card-sub">${icon('globe', 14)} 已被客户使用的来源只能停用，不能删除</span></div>
      <div class="set-toolbar-right"><button type="button" class="btn btn-primary" id="set-source-new">${icon('plus', 15)}<span>新增来源</span></button></div>
    </div>
    <div class="set-card" style="margin-top:12px">
      <div class="set-card-head"><div class="set-card-title">${icon('globe', 16)}客户来源</div><span class="set-card-sub">共 ${num(state.sourceList.length)} 个来源</span></div>
      <div class="set-table-wrap">${sourcesTableHTML(state.sourceList)}</div>
    </div>`;
    const newBtn = content.querySelector('#set-source-new');
    if (newBtn) newBtn.addEventListener('click', () => openSourceForm(container, state, null));
    content.querySelectorAll('[data-source-edit]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const src = (state.sourceList || []).find((s) => s.id === Number(btn.dataset.sourceEdit));
        if (src) openSourceForm(container, state, src);
      });
    });
    content.querySelectorAll('[data-source-toggle]').forEach((btn) => {
      btn.addEventListener('click', () => toggleSource(container, state, Number(btn.dataset.sourceToggle)));
    });
    content.querySelectorAll('[data-source-delete]').forEach((btn) => {
      btn.addEventListener('click', () => deleteSource(container, state, Number(btn.dataset.sourceDelete)));
    });
  }

  function sourcesTableHTML(sources) {
    if (!sources.length) {
      return `<div class="set-card-body">${CRM.ui.emptyState({ icon: 'globe', title: '暂无客户来源', description: '点击“新增来源”添加，例如：展会、官网询盘。' })}</div>`;
    }
    return `<table class="set-table">
      <thead><tr><th>来源名称</th><th>状态</th><th class="cell-num">排序</th><th>创建时间</th><th>操作</th></tr></thead>
      <tbody>${sources.map((s) => `
        <tr>
          <td><div class="set-user-name">${esc(s.name)}</div></td>
          <td>${s.active ? '<span class="badge badge-green">启用</span>' : '<span class="badge badge-gray">已停用</span>'}</td>
          <td class="cell-num">${num(s.sort_order)}</td>
          <td><span class="team-last-login">${esc(CRM.ui.formatDate(s.created_at))}</span></td>
          <td class="cell-actions"><div class="set-actions">
            <button type="button" class="set-action-link" data-source-edit="${s.id}">编辑</button>
            <button type="button" class="set-action-link" data-source-toggle="${s.id}">${s.active ? '停用' : '启用'}</button>
            <button type="button" class="set-action-link danger" data-source-delete="${s.id}">删除</button>
          </div></td>
        </tr>`).join('')}</tbody>
    </table>`;
  }

  function openSourceForm(container, state, source) {
    const isEdit = !!source;
    const body = `<form id="set-source-form" class="set-form" autocomplete="off">
      <div class="form-field"><label class="form-label">来源名称 <span class="req">*</span></label><input class="input" name="name" required maxlength="50" value="${esc(isEdit ? source.name : '')}" placeholder="例如：阿里巴巴国际站"></div>
      <div class="form-field"><label class="form-label">排序值</label><input class="input" type="number" name="sort_order" value="${isEdit ? Number(source.sort_order) || 0 : 0}" step="1" min="0"><div class="form-hint">数值越小越靠前</div></div>
      ${isEdit ? `<div class="form-field"><label class="form-label">状态</label><select class="select" name="active">${option('1', '启用', source.active ? '1' : '')}${option('0', '停用', source.active ? '' : '0')}</select></div>` : ''}
      <div class="set-form-hint">来源已被客户使用时不能删除（后端会拒绝），可改为停用；重命名来源时历史客户来源会自动同步更新。</div>
    </form>`;
    const footer = `<button type="button" class="btn btn-secondary" data-cancel>取消</button>
      <button type="button" class="btn btn-primary" data-save>${isEdit ? '保存修改' : '新增来源'}</button>`;
    return CRM.ui.modal({
      title: isEdit ? '编辑客户来源' : '新增客户来源',
      size: 'sm',
      body,
      footer,
      onMount: (el, close) => {
        const form = el.querySelector('#set-source-form');
        el.querySelector('[data-cancel]').addEventListener('click', close);
        el.querySelector('[data-save]').addEventListener('click', async () => {
          const d = CRM.ui.formToObject(form);
          if (!d.name) { CRM.ui.fieldError(form, '请填写来源名称'); return; }
          const payload = { name: d.name, sort_order: Number(d.sort_order) || 0 };
          if (isEdit) payload.active = d.active === '1' ? 1 : 0;
          const btn = el.querySelector('[data-save]');
          btn.disabled = true;
          try {
            if (isEdit) await CRM.api.put('/api/sources/' + source.id, payload);
            else await CRM.api.post('/api/sources', payload);
            CRM.ui.toast(isEdit ? '客户来源已更新' : '客户来源已添加', 'success');
            close();
            CRM.api.get('/api/meta').then((m) => { CRM.store.meta = m; }).catch(() => {});
            await renderSourcesTab(container, state, container.querySelector('#set-content'));
          } catch (err) {
            CRM.ui.notifyError(err);
            CRM.ui.fieldError(form, err.message || '保存失败');
            btn.disabled = false;
          }
        });
        form.addEventListener('submit', (e) => e.preventDefault());
      }
    });
  }

  async function toggleSource(container, state, sourceId) {
    const src = (state.sourceList || []).find((s) => s.id === sourceId);
    if (!src) return;
    try {
      await CRM.api.put('/api/sources/' + sourceId, {
        name: src.name,
        sort_order: Number(src.sort_order) || 0,
        active: src.active ? 0 : 1
      });
      CRM.ui.toast(src.active ? '来源已停用' : '来源已启用', 'success');
      await renderSourcesTab(container, state, container.querySelector('#set-content'));
    } catch (err) {
      CRM.ui.notifyError(err);
    }
  }

  async function deleteSource(container, state, sourceId) {
    const src = (state.sourceList || []).find((s) => s.id === sourceId);
    if (!src) return;
    const ok = await CRM.ui.confirm({
      title: '删除客户来源',
      message: `确认删除来源「${src.name}」？`,
      detail: '如果该来源仍被客户使用，后端会拒绝删除并提示使用数量，此时请改为停用。',
      confirmText: '删除',
      danger: true
    });
    if (!ok) return;
    try {
      await CRM.api.del('/api/sources/' + sourceId);
      CRM.ui.toast('客户来源已删除', 'success');
      CRM.api.get('/api/meta').then((m) => { CRM.store.meta = m; }).catch(() => {});
      await renderSourcesTab(container, state, container.querySelector('#set-content'));
    } catch (err) {
      CRM.ui.notifyError(err);
    }
  }

  /* ================================================================== */
  /* 字典配置（只读 + 权限矩阵）                                        */
  /* ================================================================== */
  function renderDictTab(container, state, content) {
    const meta = CRM.store.meta || {};
    const types = meta.customer_types || ['直客', '同行'];
    const levels = meta.customer_levels || ['普通', '重点'];
    const stages = meta.stages || [];
    const coopStatuses = meta.cooperation_statuses || ['未合作', '已合作'];
    const coopHealths = meta.coop_health || ['良好', '正常', '预警', '流失风险'];
    const kinds = meta.followup_kinds || ['开发', '合作'];
    const methods = meta.follow_methods || [];
    const taskStatuses = meta.task_statuses || [];
    const colors = CRM.ui.STAGE_COLOR || {};
    const coopColors = meta.cooperation_colors || {};
    const healthColors = meta.coop_health_colors || {};
    const stageGroup = meta.stage_group || {};
    const devStages = meta.dev_stages || stages.filter((s) => stageGroup[s] !== '已合作');
    const coopStages = meta.coop_stages || stages.filter((s) => stageGroup[s] === '已合作');

    const chips = (items, extra) => `<div class="set-chips">${items.map((it) => `<span class="set-chip">${extra ? extra(it) : ''}${esc(it)}</span>`).join('')}</div>`;
    content.innerHTML = `<div class="set-dict-grid">
      <div class="set-dict-card">
        <div class="set-dict-head"><span class="set-dict-title">客户性质</span><span class="set-tag-fixed">${icon('lock', 11)}系统内置</span></div>
        <p class="set-dict-desc">客户档案必填字段，只有直客（BCO 货主）与同行（NVOCC、海外代理、报关行、拖车行、仓储统一归入）两类，决定画像字段与跟进重点。</p>
        ${chips(types)}
      </div>
      <div class="set-dict-card">
        <div class="set-dict-head"><span class="set-dict-title">合作状态</span><span class="set-tag-fixed">${icon('lock', 11)}系统内置</span></div>
        <p class="set-dict-desc">未合作跟进开发过程、已合作跟进合作情况，两类记录与阶段按状态分开。</p>
        ${chips(coopStatuses, (s) => `<span class="set-chip-dot" style="background:${coopColors[s] || '#94a3b8'}"></span>`)}
      </div>
      <div class="set-dict-card">
        <div class="set-dict-head"><span class="set-dict-title">合作健康度</span><span class="set-tag-fixed">${icon('lock', 11)}系统内置</span></div>
        <p class="set-dict-desc">仅已合作客户可用，「预警 / 流失风险」会进入工作台与报表的合作预警名单。</p>
        ${chips(coopHealths, (s) => `<span class="set-chip-dot" style="background:${healthColors[s] || '#94a3b8'}"></span>`)}
      </div>
      <div class="set-dict-card">
        <div class="set-dict-head"><span class="set-dict-title">客户等级</span><span class="set-tag-fixed">${icon('lock', 11)}系统内置</span></div>
        <p class="set-dict-desc">客户重要程度标识，固定为普通 / 重点两种，重点客户会在列表中突出显示。</p>
        ${chips(levels)}
      </div>
      <div class="set-dict-card">
        <div class="set-dict-head"><span class="set-dict-title">阶段（10 个）</span><span class="set-tag-fixed">${icon('lock', 11)}系统内置</span></div>
        <p class="set-dict-desc">按合作状态分两组。未合作 6 个开发阶段：${esc(devStages.join(' / '))}；已合作 4 个合作阶段：${esc(coopStages.join(' / '))}。阶段与合作状态强绑定，推进到「试单中」自动转已合作，退回开发阶段自动转未合作，变更写入历史。</p>
        ${chips(stages, (s) => `<span class="set-chip-dot" style="background:${colors[s] || '#94a3b8'}"></span>`)}
      </div>
      <div class="set-dict-card">
        <div class="set-dict-head"><span class="set-dict-title">记录类型</span><span class="set-tag-fixed">${icon('lock', 11)}系统内置</span></div>
        <p class="set-dict-desc">开发过程记录记「开发」，合作情况记录记「合作」；类型必须与客户合作状态一致（已合作客户可保留早期开发记录）。</p>
        ${chips(kinds)}
      </div>
      <div class="set-dict-card">
        <div class="set-dict-head"><span class="set-dict-title">跟进方式</span><span class="set-tag-fixed">${icon('lock', 11)}系统内置</span></div>
        <p class="set-dict-desc">新增记录时选择的沟通方式，用于跟进方式分布统计。</p>
        ${chips(methods)}
      </div>
      <div class="set-dict-card">
        <div class="set-dict-head"><span class="set-dict-title">任务状态</span><span class="set-tag-fixed">${icon('lock', 11)}系统内置</span></div>
        <p class="set-dict-desc">任务的三种状态，完成 / 重新打开操作会自动更新状态与完成时间。</p>
        ${chips(taskStatuses)}
      </div>
    </div>
    <div class="set-readonly-note">${icon('shield', 15)} 以上字典均为系统内置固定值，前端与接口均不可修改，以保证历史数据口径一致。客户来源可在「客户来源」页签中维护。</div>
    <div class="set-card" style="margin-top:16px">
      <div class="set-card-head">
        <div class="set-card-title">${icon('shield', 16)}两类账号权限矩阵</div>
        <span class="set-card-sub">业务账户的客户操作权限可在「账号管理」逐项开关</span>
      </div>
      <div class="set-matrix-wrap">
        <table class="set-matrix">
          <thead><tr><th>功能范围</th><th>管理员账户</th><th>业务账户</th></tr></thead>
          <tbody>${MATRIX.map((row) => `<tr>
            <th>${esc(row.feature)}</th>
            <td class="matrix-admin">${esc(row.admin)}</td>
            <td>${esc(row.staff)}</td>
          </tr>`).join('')}</tbody>
        </table>
      </div>
    </div>`;
  }

  /* ================================================================== */
  /* 操作日志（管理员）                                                 */
  /* ================================================================== */
  function logsParams(state) {
    const l = state.logs;
    return {
      page: l.page,
      page_size: l.pageSize,
      action: l.action,
      entity_type: l.entity,
      actor_id: l.actor,
      search: l.search,
      from: l.from,
      to: l.to
    };
  }

  function logsToolbarHTML(state) {
    const l = state.logs;
    const actionOptions = (l.actions || []).map((a) => option(a, ACTION_LABELS[a] || a, l.action)).join('');
    const actorOptions = (l.users || []).map((u) => option(u.id, `${u.name}（${u.username}）`, l.actor)).join('');
    const entityOptions = Object.keys(ENTITY_LABELS).map((k) => option(k, ENTITY_LABELS[k], l.entity)).join('');
    return `<div class="set-toolbar">
      <div class="set-toolbar-left">
        <select class="select" id="set-log-action" aria-label="操作类型">${option('', '全部操作', l.action)}${actionOptions}</select>
        <select class="select" id="set-log-entity" aria-label="对象类型">${option('', '全部对象', l.entity)}${entityOptions}</select>
        <select class="select" id="set-log-actor" aria-label="操作人">${option('', '全部操作人', l.actor)}${actorOptions}</select>
        <input type="date" class="input" id="set-log-from" value="${esc(l.from)}" aria-label="开始日期">
        <span class="muted">至</span>
        <input type="date" class="input" id="set-log-to" value="${esc(l.to)}" aria-label="结束日期">
        <div class="set-search">${icon('search', 15)}<input class="input" id="set-log-search" type="search" placeholder="搜索操作人 / 详情" value="${esc(l.search)}" autocomplete="off"></div>
        <button type="button" class="btn btn-secondary btn-sm" id="set-log-reset">${icon('refresh', 14)}<span>重置</span></button>
      </div>
    </div>`;
  }

  async function renderLogsTab(container, state, content) {
    state.logs.page = 1;
    const [logsData, usersData] = await Promise.all([
      CRM.api.get('/api/logs', logsParams(state)),
      CRM.api.get('/api/users').catch(() => ({ users: [] }))
    ]);
    state.logs.actions = logsData.actions || [];
    state.logs.users = usersData.users || [];
    content.innerHTML = logsToolbarHTML(state) + `<div class="set-card" id="set-logs-card" style="margin-top:12px">
      <div class="set-card-head">
        <div class="set-card-title">${icon('file', 16)}操作日志</div>
        <span class="set-card-sub" id="set-logs-count">共 ${num(logsData.pagination.total)} 条</span>
      </div>
      <div id="set-logs-body">${logsBodyHTML(logsData)}</div>
    </div>`;
    bindLogsTab(container, state);
    bindLogsPagination(container, state);
  }

  function bindLogsTab(container, state) {
    const action = container.querySelector('#set-log-action');
    if (action) action.addEventListener('change', () => { state.logs.action = action.value; state.logs.page = 1; refreshLogs(container, state); });
    const entity = container.querySelector('#set-log-entity');
    if (entity) entity.addEventListener('change', () => { state.logs.entity = entity.value; state.logs.page = 1; refreshLogs(container, state); });
    const actor = container.querySelector('#set-log-actor');
    if (actor) actor.addEventListener('change', () => { state.logs.actor = actor.value; state.logs.page = 1; refreshLogs(container, state); });
    const from = container.querySelector('#set-log-from');
    if (from) from.addEventListener('change', () => { state.logs.from = from.value; state.logs.page = 1; refreshLogs(container, state); });
    const to = container.querySelector('#set-log-to');
    if (to) to.addEventListener('change', () => { state.logs.to = to.value; state.logs.page = 1; refreshLogs(container, state); });
    const search = container.querySelector('#set-log-search');
    if (search) {
      search.addEventListener('input', CRM.ui.debounce(() => {
        state.logs.search = search.value.trim();
        state.logs.page = 1;
        refreshLogs(container, state);
      }, 350));
    }
    const reset = container.querySelector('#set-log-reset');
    if (reset) {
      reset.addEventListener('click', () => {
        state.logs.action = '';
        state.logs.entity = '';
        state.logs.actor = '';
        state.logs.search = '';
        state.logs.from = '';
        state.logs.to = '';
        state.logs.page = 1;
        renderLogsTab(container, state, container.querySelector('#set-content'));
      });
    }
  }

  async function refreshLogs(container, state) {
    const body = container.querySelector('#set-logs-body');
    if (!body) return;
    body.innerHTML = CRM.ui.skeleton(3);
    try {
      const data = await CRM.api.get('/api/logs', logsParams(state));
      body.innerHTML = logsBodyHTML(data);
      const count = container.querySelector('#set-logs-count');
      if (count) count.textContent = `共 ${num(data.pagination.total)} 条`;
      bindLogsPagination(container, state);
    } catch (err) {
      body.innerHTML = errorPane(err, 'set-logs-retry');
      const retry = body.querySelector('#set-logs-retry');
      if (retry) retry.addEventListener('click', () => refreshLogs(container, state));
      CRM.ui.notifyError(err);
    }
  }

  function bindLogsPagination(container, state) {
    const footer = container.querySelector('#set-logs-footer');
    if (!footer) return;
    CRM.ui.bindPagination(footer, (page) => {
      state.logs.page = page;
      refreshLogs(container, state);
    });
  }

  function logsBodyHTML(data) {
    if (!data.logs || !data.logs.length) {
      return `<div class="set-card-body">${CRM.ui.emptyState({ icon: 'file', title: '没有匹配的操作日志', description: '调整筛选条件后再试。' })}</div>`;
    }
    const rows = data.logs.map((log) => `
      <tr>
        <td><span class="team-last-login">${esc(CRM.ui.formatDateTime(log.created_at))}</span></td>
        <td>${esc(log.actor_name || '系统')}</td>
        <td>${log.role_label ? `<span class="badge ${ROLE_BADGE[log.actor_role] || 'badge-gray'}">${esc(log.role_label)}</span>` : '—'}</td>
        <td><span class="badge badge-blue">${esc(ACTION_LABELS[log.action] || log.action)}</span></td>
        <td><span class="set-entity">${esc(ENTITY_LABELS[log.entity_type] || log.entity_type || '—')}${log.entity_id ? `<span class="set-entity-id">#${log.entity_id}</span>` : ''}</span></td>
        <td>${logDetailHTML(log.detail)}</td>
      </tr>`).join('');
    return `<div class="set-table-wrap">
        <table class="set-table">
          <thead><tr><th>时间</th><th>操作人</th><th>角色</th><th>动作</th><th>对象</th><th>详情</th></tr></thead>
          <tbody>${rows}</tbody>
        </table>
      </div>
      <div class="set-footer" id="set-logs-footer">${CRM.ui.paginationHTML(data.pagination)}</div>`;
  }

  function logDetailHTML(detail) {
    const d = detail && typeof detail === 'object' ? detail : {};
    const keys = Object.keys(d);
    if (!keys.length) return '<span class="muted">—</span>';
    const brief = keys.slice(0, 3).map((k) => {
      const v = d[k];
      return `${DETAIL_KEY_LABELS[k] || k}: ${typeof v === 'object' && v !== null ? JSON.stringify(v) : v}`;
    }).join('，');
    return `<div class="set-log-summary" title="${esc(brief)}">${esc(CRM.ui.truncate(brief, 56))}</div>
      <details class="set-detail"><summary>查看详情</summary><pre class="set-detail-pre">${esc(JSON.stringify(d, null, 2))}</pre></details>`;
  }

  /* ================================================================== */
  /* 导入记录（管理员）                                                 */
  /* ================================================================== */
  async function renderImportsTab(container, state, content) {
    content.innerHTML = CRM.ui.skeleton(3);
    const data = await CRM.api.get('/api/imports', { page: state.imports.page, page_size: state.imports.pageSize });
    content.innerHTML = `<div class="set-card">
      <div class="set-card-head">
        <div class="set-card-title">${icon('upload', 16)}客户导入记录</div>
        <span class="set-card-sub">共 ${num(data.pagination.total)} 次成功导入 · 展示总数 / 成功 / 失败 / 重复</span>
      </div>
      ${importsTableHTML(data.imports)}
      <div class="set-footer" id="set-imports-footer">${CRM.ui.paginationHTML(data.pagination)}</div>
    </div>`;
    CRM.ui.bindPagination(container.querySelector('#set-imports-footer'), (page) => {
      state.imports.page = page;
      renderImportsTab(container, state, content);
    });
  }

  function importsTableHTML(imports) {
    if (!imports || !imports.length) {
      return `<div class="set-card-body">${CRM.ui.emptyState({ icon: 'upload', title: '暂无导入记录', description: '在客户管理中通过 Excel 导入客户后，这里会记录每次导入结果。' })}</div>`;
    }
    return `<div class="set-table-wrap">
      <table class="set-table">
        <thead><tr><th>文件名</th><th>操作人</th><th class="cell-num">总数</th><th class="cell-num">成功</th><th class="cell-num">失败</th><th class="cell-num">重复</th><th>导入时间</th><th>详情</th></tr></thead>
        <tbody>${imports.map((imp) => `
          <tr>
            <td><div class="set-user-name">${icon('excel', 15)} ${esc(imp.filename)}</div></td>
            <td>${esc(imp.user_name || '—')}</td>
            <td class="cell-num">${num(imp.total_rows)}</td>
            <td class="cell-num"><span class="badge badge-green">${num(imp.success_rows)}</span></td>
            <td class="cell-num">${Number(imp.failed_rows) ? `<span class="badge badge-red">${num(imp.failed_rows)}</span>` : '<span class="badge badge-gray">0</span>'}</td>
            <td class="cell-num">${num(imp.duplicate_rows)}</td>
            <td><span class="team-last-login">${esc(CRM.ui.formatDateTime(imp.created_at))}</span></td>
            <td>${importDetailHTML(imp)}</td>
          </tr>`).join('')}</tbody>
      </table>
    </div>`;
  }

  function importDetailHTML(imp) {
    const d = imp.detail || {};
    const errors = Array.isArray(d.errors) ? d.errors : [];
    return `<details class="set-detail"><summary>展开</summary>
      <div class="set-import-errors">
        <div class="set-import-ok">重复数据：${d.duplicate_action === 'import' ? '已随导入写入' : '已跳过'}</div>
        ${errors.length
          ? errors.map((e) => `<div class="set-import-error"><strong>第 ${esc(e.row_number)} 行${e.company_name ? ' · ' + esc(e.company_name) : ''}</strong><div>${esc((e.reasons || []).join('；'))}</div></div>`).join('')
          : '<div class="muted text-sm">没有错误明细</div>'}
      </div>
    </details>`;
  }

  /* ================================================================== */
  /* 回收站（管理员）                                                   */
  /* ================================================================== */
  async function renderRecycleTab(container, state, content) {
    content.innerHTML = `<div class="set-toolbar">
      <div class="set-toolbar-left">
        <div class="set-search">${icon('search', 15)}<input class="input" id="set-recycle-search" type="search" placeholder="搜索公司名称 / 联系人 / 电话" value="${esc(state.recycle.search)}" autocomplete="off"></div>
        <span class="set-card-sub">删除的客户进入回收站，恢复后回到原负责人名下</span>
      </div>
    </div>
    <div class="set-card" style="margin-top:12px">
      <div class="set-card-head"><div class="set-card-title">${icon('trash', 16)}回收站</div><span class="set-card-sub" id="set-recycle-count"></span></div>
      <div id="set-recycle-body">${CRM.ui.skeleton(3)}</div>
    </div>`;
    const search = container.querySelector('#set-recycle-search');
    if (search) {
      search.addEventListener('input', CRM.ui.debounce(() => {
        state.recycle.search = search.value.trim();
        state.recycle.page = 1;
        refreshRecycle(container, state);
      }, 350));
    }
    await refreshRecycle(container, state);
  }

  async function refreshRecycle(container, state) {
    const body = container.querySelector('#set-recycle-body');
    if (!body) return;
    body.innerHTML = CRM.ui.skeleton(3);
    try {
      const data = await CRM.api.get('/api/customers/deleted', {
        page: state.recycle.page,
        page_size: state.recycle.pageSize,
        search: state.recycle.search
      });
      body.innerHTML = recycleBodyHTML(data);
      const count = container.querySelector('#set-recycle-count');
      if (count) count.textContent = `共 ${num(data.pagination.total)} 个已删除客户`;
      CRM.ui.bindPagination(container.querySelector('#set-recycle-footer'), (page) => {
        state.recycle.page = page;
        refreshRecycle(container, state);
      });
      container.querySelectorAll('[data-recycle-restore]').forEach((btn) => {
        btn.addEventListener('click', () => restoreCustomer(container, state, Number(btn.dataset.recycleRestore)));
      });
    } catch (err) {
      body.innerHTML = errorPane(err, 'set-recycle-retry');
      const retry = body.querySelector('#set-recycle-retry');
      if (retry) retry.addEventListener('click', () => refreshRecycle(container, state));
      CRM.ui.notifyError(err);
    }
  }

  function recycleBodyHTML(data) {
    if (!data.customers || !data.customers.length) {
      return `<div class="set-card-body">${CRM.ui.emptyState({ icon: 'trash', title: '回收站是空的', description: '管理员删除的客户会出现在这里，可随时恢复。' })}</div>`;
    }
    return `<div class="set-table-wrap">
        <table class="set-table">
          <thead><tr><th>客户</th><th>类型</th><th>阶段</th><th>原负责人</th><th>删除人</th><th>删除时间</th><th>操作</th></tr></thead>
          <tbody>${data.customers.map((c) => `
            <tr>
              <td><div class="set-recycle-company">
                <strong>${esc(c.company_name)}</strong>
                <span class="set-recycle-code">${esc(c.code || '')}${c.team_name ? ' · ' + esc(c.team_name) : ''}</span>
              </div></td>
              <td>${CRM.ui.typeBadge(c.customer_type)}</td>
              <td>${CRM.ui.stageBadge(c.stage)}</td>
              <td>${esc(c.owner_name || '—')}</td>
              <td>${esc(c.deleter_name || '—')}</td>
              <td><span class="team-last-login">${esc(CRM.ui.formatDateTime(c.deleted_at))}</span></td>
              <td><button type="button" class="set-action-link" data-recycle-restore="${c.id}">恢复</button></td>
            </tr>`).join('')}</tbody>
        </table>
      </div>
      <div class="set-footer" id="set-recycle-footer">${CRM.ui.paginationHTML(data.pagination)}</div>`;
  }

  async function restoreCustomer(container, state, customerId) {
    const ok = await CRM.ui.confirm({
      title: '恢复客户',
      message: '确认将该客户从回收站恢复？',
      detail: '恢复后客户回到原负责人名下，相关跟进记录与任务同步恢复可见。',
      confirmText: '确认恢复'
    });
    if (!ok) return;
    try {
      await CRM.api.post('/api/customers/' + customerId + '/restore');
      CRM.ui.toast('客户已恢复', 'success');
      await refreshRecycle(container, state);
    } catch (err) {
      CRM.ui.notifyError(err);
    }
  }

  /* ================================================================== */
  /* 账号安全（所有角色）                                               */
  /* ================================================================== */
  function renderSecurityTab(container, state, content) {
    const user = CRM.store.user;
    content.innerHTML = `<div class="set-security">
      <div class="set-account-card">
        <div class="set-account-top">
          ${CRM.ui.avatar(user.name, 48)}
          <div>
            <div class="set-account-name">${esc(user.name)}</div>
            <div class="set-account-role">${esc(user.role_label || ROLE_LABELS[user.role] || user.role)}${user.team_name ? ' · ' + esc(user.team_name) : ''}</div>
          </div>
        </div>
        <div class="set-account-meta">
          <div class="set-account-row"><span>登录账号</span><span>${esc(user.username)}</span></div>
          <div class="set-account-row"><span>所属团队</span><span>${esc(user.team_name || '未加入团队')}</span></div>
          <div class="set-account-row"><span>手机号</span><span>${esc(user.phone || '未填写')}</span></div>
          <div class="set-account-row"><span>邮箱</span><span>${esc(user.email || '未填写')}</span></div>
          <div class="set-account-row"><span>数据范围</span><span>${user.role === 'admin' ? '全部客户（管理员）' : '仅本人负责客户'}</span></div>
          <div class="set-account-row"><span>业务权限</span><span>${user.role === 'admin' ? '全部权限' : (CRM.store.meta.permissions.permission_items || []).filter((it) => (user.permissions || {})[it.key]).map((it) => it.label).join('、') || '未授予操作权限'}</span></div>
        </div>
      </div>
      <div class="set-security-form">
        <div class="set-card-head"><div class="set-card-title">${icon('key', 16)}修改登录密码</div><span class="set-card-sub">修改成功后其他设备需重新登录</span></div>
        <form id="set-password-form" class="set-form" autocomplete="off">
          <div class="form-field full"><label class="form-label">原密码 <span class="req">*</span></label><input class="input" type="password" name="old_password" required autocomplete="current-password" placeholder="请输入当前登录密码"></div>
          <div class="form-field"><label class="form-label">新密码 <span class="req">*</span></label><input class="input" type="password" name="new_password" required minlength="8" autocomplete="new-password" placeholder="至少 8 个字符"></div>
          <div class="form-field"><label class="form-label">确认新密码 <span class="req">*</span></label><input class="input" type="password" name="confirm_password" required minlength="8" autocomplete="new-password" placeholder="再次输入新密码"></div>
          <div class="set-form-hint">建议使用字母 + 数字 + 符号的组合，至少 8 位。修改密码操作会写入审计日志，当前会话保持登录。</div>
          <div class="set-form-actions">
            <button type="reset" class="btn btn-secondary">清空</button>
            <button type="submit" class="btn btn-primary" id="set-password-save">${icon('check', 15)}<span>保存新密码</span></button>
          </div>
        </form>
      </div>
    </div>`;
    const form = content.querySelector('#set-password-form');
    if (!form) return;
    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      const d = CRM.ui.formToObject(form);
      if (!d.old_password) { CRM.ui.fieldError(form, '请输入原密码'); return; }
      if (!d.new_password || d.new_password.length < 8) { CRM.ui.fieldError(form, '新密码至少需要 8 个字符'); return; }
      if (d.new_password === d.old_password) { CRM.ui.fieldError(form, '新密码不能与原密码相同'); return; }
      if (d.new_password !== d.confirm_password) { CRM.ui.fieldError(form, '两次输入的新密码不一致'); return; }
      const btn = content.querySelector('#set-password-save');
      btn.disabled = true;
      try {
        await CRM.api.post('/api/auth/password', { old_password: d.old_password, new_password: d.new_password });
        CRM.ui.toast('密码已更新，其他设备需要重新登录', 'success');
        form.reset();
      } catch (err) {
        CRM.ui.notifyError(err);
        CRM.ui.fieldError(form, err.message || '修改失败');
      } finally {
        btn.disabled = false;
      }
    });
  }

  /* ================================================================== */
  /* 页面注册                                                           */
  /* ================================================================== */
  CRM.pages.settings = {
    title: '系统设置',
    subtitle: '用户、团队、字典与数据安全',
    async render(container, route) {
      const query = (route && route.query) || {};
      const state = {
        tab: resolveTab(query),
        meta: CRM.store.meta || {},
        teamList: [],
        sourceList: [],
        logs: {
          page: 1,
          pageSize: 20,
          action: '',
          entity: '',
          actor: '',
          search: '',
          from: '',
          to: '',
          actions: [],
          users: []
        },
        imports: { page: 1, pageSize: 20 },
        recycle: { page: 1, pageSize: 20, search: '' }
      };

      container.innerHTML = pageHTML(state);
      bindTabs(container, state);
      await renderTab(container, state);
    }
  };

  function bindTabs(container, state) {
    container.querySelectorAll('.set-tab').forEach((btn) => {
      btn.addEventListener('click', () => {
        const key = btn.dataset.tab;
        if (key === state.tab) return;
        state.tab = key;
        activateTab(container, key);
        renderTab(container, state);
      });
    });
  }
})();
