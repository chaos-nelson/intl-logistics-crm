/* 国际物流CRM · accounts.js
 * #/accounts 账号管理（仅管理员）：
 *   管理员账户 / 业务账户的查询、新增、编辑、停用、删除，
 *   重置密码、配置业务账户权限、按团队分组、客户分配与离职回收。
 * 数据来自 /api/users、/api/teams、/api/customers*；所有权限由后端二次校验。
 */
(function () {
  'use strict';

  const esc = (v) => CRM.ui.esc(v === null || v === undefined ? '' : v);
  const num = (v) => CRM.ui.formatNumber(Number(v) || 0);
  const icon = (name, size) => CRM.ui.icon(name, size);
  const isAdmin = () => CRM.store.user && CRM.store.user.role === 'admin';

  const ROLE_BADGE = { admin: 'badge-purple', staff: 'badge-cyan' };
  const STATUS_BADGE = {
    active: '<span class="badge badge-green">启用</span>',
    disabled: '<span class="badge badge-gray">已停用</span>'
  };

  function permissionItems() {
    const meta = CRM.store.meta || {};
    return (meta.permissions && meta.permissions.permission_items) || [];
  }

  function defaultPermissions() {
    const out = {};
    permissionItems().forEach((item) => { out[item.key] = !!item.default; });
    return out;
  }

  function option(value, label, selected) {
    return `<option value="${esc(value)}"${String(selected) === String(value) ? ' selected' : ''}>${esc(label)}</option>`;
  }

  function errorCard(err, retryId) {
    return `<div class="set-card"><div class="set-card-body">${CRM.ui.emptyState({
      icon: 'alertCircle',
      title: '账号数据加载失败',
      description: (err && err.message) || '请稍后重试',
      actionHtml: `<button type="button" class="btn btn-primary btn-sm" id="${retryId}">重新加载</button>`
    })}</div></div>`;
  }

  function todayStr() { return (CRM.store && CRM.store.today) || CRM.ui.todayStr(); }
  function monthStartStr() { return todayStr().slice(0, 7) + '-01'; }

  /* ------------------------------------------------------------------ */
  /* 页头                                                               */
  /* ------------------------------------------------------------------ */
  function headerHTML() {
    return CRM.ui.pageHeader({
      title: '账号管理',
      subtitle: '管理员统管全部客户与账号：新增业务账户、重置密码、逐项配置权限、回收离职客户',
      actions: [
        `<button type="button" class="btn btn-primary" id="acct-new">${icon('plus', 16)}<span>新增账号</span></button>`,
        `<button type="button" class="btn btn-secondary" id="acct-handover">${icon('transfer', 16)}<span>客户分配 / 回收</span></button>`
      ].join('')
    });
  }

  /* ------------------------------------------------------------------ */
  /* 数据加载                                                           */
  /* ------------------------------------------------------------------ */
  async function loadUsers(state) {
    const f = state.filters;
    const data = await CRM.api.get('/api/users', {
      search: f.search,
      role: f.role,
      team_id: f.team_id,
      status: f.status
    });
    state.users = data.users || [];
    return state.users;
  }

  async function loadTeams(state) {
    const data = await CRM.api.get('/api/teams');
    state.teams = data.teams || [];
    return state.teams;
  }

  async function refresh(container, state) {
    const body = container.querySelector('#acct-body');
    if (!body) return;
    body.innerHTML = CRM.ui.skeleton(4);
    try {
      await Promise.all([loadUsers(state), loadTeams(state)]);
      renderBody(container, state);
    } catch (err) {
      body.innerHTML = errorCard(err, 'acct-retry');
      const retry = body.querySelector('#acct-retry');
      if (retry) retry.addEventListener('click', () => refresh(container, state));
      CRM.ui.notifyError(err);
    }
  }

  /* ------------------------------------------------------------------ */
  /* 页面主体                                                           */
  /* ------------------------------------------------------------------ */
  function statsHTML(state) {
    const users = state.users || [];
    const admins = users.filter((u) => u.role === 'admin');
    const staff = users.filter((u) => u.role === 'staff');
    const activeStaff = staff.filter((u) => u.status === 'active');
    const disabled = users.filter((u) => u.status !== 'active');
    const customers = users.reduce((s, u) => s + (Number(u.customer_count) || 0), 0);
    return `<div class="team-stats acct-stats">
      ${CRM.ui.statCard({ label: '管理员账户', value: admins.length, icon: 'shield', color: 'purple', foot: '拥有系统全部权限' })}
      ${CRM.ui.statCard({ label: '业务账户', value: staff.length, icon: 'user', color: 'blue', foot: `启用 ${activeStaff.length} 个 · 停用 ${staff.length - activeStaff.length} 个` })}
      ${CRM.ui.statCard({ label: '客户总数', value: num(customers), icon: 'customers', color: 'cyan', foot: '全部业务账户名下客户合计' })}
      ${CRM.ui.statCard({ label: '已停用账号', value: disabled.length, icon: 'lock', color: 'amber', foot: '停用后无法登录，历史数据保留' })}
    </div>`;
  }

  function toolbarHTML(state) {
    const f = state.filters;
    return `<div class="set-toolbar">
      <div class="set-toolbar-left">
        <div class="set-search">${icon('search', 15)}<input class="input" id="acct-search" type="search" placeholder="搜索姓名 / 账号 / 手机 / 邮箱" value="${esc(f.search || '')}" autocomplete="off"></div>
        <select class="select" id="acct-role" aria-label="按账号类型筛选">${option('', '全部类型', f.role)}${option('admin', '管理员', f.role)}${option('staff', '业务账户', f.role)}</select>
        <select class="select" id="acct-team" aria-label="按团队筛选">${option('', '全部团队', f.team_id)}${state.teams.map((t) => option(t.id, t.name, f.team_id)).join('')}</select>
        <select class="select" id="acct-status" aria-label="按状态筛选">${option('', '全部状态', f.status)}${option('active', '启用', f.status)}${option('disabled', '已停用', f.status)}</select>
      </div>
      <div class="set-toolbar-right">
        <button type="button" class="btn btn-ghost" id="acct-teams-new">${icon('team', 15)}<span>新增团队</span></button>
        <button type="button" class="btn btn-primary" id="acct-new-2">${icon('plus', 15)}<span>新增账号</span></button>
      </div>
    </div>`;
  }

  function permissionCount(u) {
    if (u.role === 'admin') return '全部权限';
    const perms = u.permissions || {};
    const total = permissionItems().length || 8;
    const on = permissionItems().filter((it) => perms[it.key]).length;
    return `${on}/${total} 项`;
  }

  function accountTableHTML(state) {
    const users = state.users || [];
    const me = CRM.store.user || {};
    if (!users.length) {
      return `<div class="set-card-body">${CRM.ui.emptyState({
        icon: 'user', title: '没有匹配的账号', description: '调整筛选条件，或点击“新增账号”创建业务账户。'
      })}</div>`;
    }
    const rows = users.map((u) => `
      <tr class="${u.status === 'active' ? '' : 'is-disabled'}">
        <td>
          <div class="set-user">
            ${CRM.ui.avatar(u.name, 34)}
            <div class="set-user-main">
              <div class="set-user-name">${esc(u.name)}${u.id === me.id ? ' <span class="badge badge-blue">当前账号</span>' : ''}</div>
              <div class="set-user-sub">@${esc(u.username)} · ID ${u.id}</div>
            </div>
          </div>
        </td>
        <td><span class="badge ${ROLE_BADGE[u.role] || 'badge-gray'}">${esc(u.role_label || CRM.constants.ROLE_LABELS[u.role] || u.role)}</span></td>
        <td>${esc(u.team_name || '未分组')}</td>
        <td>${STATUS_BADGE[u.status] || esc(u.status)}</td>
        <td class="set-muted-cell">${u.role === 'admin' ? '全部客户' : `仅本人客户（${num(u.customer_count)} 家）`}</td>
        <td class="set-muted-cell">
          ${u.role === 'admin'
            ? '<span class="acct-perm-all">全部权限</span>'
            : `<button type="button" class="set-action-link" data-acct-perm="${u.id}">${esc(permissionCount(u))}</button>`}
        </td>
        <td class="cell-num">${num(u.customer_count)}</td>
        <td><span class="team-last-login${u.last_login_at ? '' : ' never'}">${u.last_login_at ? esc(CRM.ui.formatDateTime(u.last_login_at)) : '从未登录'}</span></td>
        <td class="cell-actions">
          <div class="set-actions">
            <button type="button" class="set-action-link" data-acct-edit="${u.id}">编辑</button>
            <button type="button" class="set-action-link" data-acct-reset="${u.id}">重置密码</button>
            <button type="button" class="set-action-link" data-acct-reclaim="${u.id}"${Number(u.customer_count) ? '' : ' disabled title="该账号名下没有客户"'}>回收客户</button>
            <button type="button" class="set-action-link danger" data-acct-delete="${u.id}"${u.id === me.id ? ' disabled title="不能删除当前登录账号"' : ''}>删除</button>
          </div>
        </td>
      </tr>`).join('');
    return `<div class="set-table-wrap">
      <table class="set-table acct-table">
        <thead><tr>
          <th>账号</th><th>类型</th><th>团队</th><th>状态</th><th>数据范围</th><th>权限</th>
          <th class="cell-num">客户数</th><th>最近登录</th><th>操作</th>
        </tr></thead>
        <tbody>${rows}</tbody>
      </table>
    </div>`;
  }

  function teamsCardHTML(state) {
    const teams = state.teams || [];
    const rows = teams.length
      ? teams.map((t) => `
        <tr>
          <td><div class="set-user-name">${icon('team', 14)} ${esc(t.name)}</div><div class="set-user-sub">${esc(t.description || '—')}</div></td>
          <td>${esc(t.leader_name || '未指定')}</td>
          <td class="cell-num">${num(t.member_count)}</td>
          <td class="cell-num">${num(t.customer_count)}</td>
          <td><span class="team-last-login">${esc(CRM.ui.formatDate(t.created_at))}</span></td>
          <td class="cell-actions"><div class="set-actions">
            <button type="button" class="set-action-link" data-team-edit="${t.id}">编辑</button>
            <button type="button" class="set-action-link danger" data-team-delete="${t.id}">删除</button>
          </div></td>
        </tr>`).join('')
      : `<tr><td colspan="6"><div class="acct-empty-inline">${icon('team', 18)} 暂无团队，可先新增团队再把业务账户分配进去。</div></td></tr>`;
    return `<div class="set-card acct-teams-card">
      <div class="set-card-head">
        <div class="set-card-title">${icon('team', 16)}团队分组</div>
        <span class="set-card-sub">团队只影响组织归属与统计，不产生跨账号的数据查看权限</span>
      </div>
      <div class="set-table-wrap">
        <table class="set-table">
          <thead><tr><th>团队</th><th>组长</th><th class="cell-num">成员</th><th class="cell-num">客户</th><th>创建时间</th><th>操作</th></tr></thead>
          <tbody>${rows}</tbody>
        </table>
      </div>
    </div>`;
  }

  function renderBody(container, state) {
    const body = container.querySelector('#acct-body');
    if (!body) return;
    body.innerHTML = statsHTML(state) + toolbarHTML(state)
      + `<div class="set-card acct-list-card">
          <div class="set-card-head">
            <div class="set-card-title">${icon('user', 16)}账号列表</div>
            <span class="set-card-sub">共 ${num((state.users || []).length)} 个账号 · 业务账户只能看到本人负责的客户</span>
          </div>
          <div id="acct-table-slot">${accountTableHTML(state)}</div>
        </div>`
      + teamsCardHTML(state);
    bindBody(container, state);
  }

  function bindBody(container, state) {
    const search = container.querySelector('#acct-search');
    if (search) {
      search.addEventListener('input', CRM.ui.debounce(() => {
        state.filters.search = search.value.trim();
        refresh(container, state);
      }, 320));
    }
    ['role', 'team', 'status'].forEach((key) => {
      const el = container.querySelector('#acct-' + key);
      if (!el) return;
      el.addEventListener('change', () => {
        state.filters[key === 'team' ? 'team_id' : key] = el.value;
        refresh(container, state);
      });
    });
    container.querySelectorAll('#acct-new, #acct-new-2').forEach((btn) => {
      btn.addEventListener('click', () => openAccountForm(container, state, null));
    });
    const handover = container.querySelector('#acct-handover');
    if (handover) handover.addEventListener('click', () => openHandover(container, state));
    const teamsNew = container.querySelector('#acct-teams-new');
    if (teamsNew) teamsNew.addEventListener('click', () => openTeamForm(container, state, null));

    container.querySelectorAll('[data-acct-edit]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const u = (state.users || []).find((x) => x.id === Number(btn.dataset.acctEdit));
        if (u) openAccountForm(container, state, u);
      });
    });
    container.querySelectorAll('[data-acct-perm]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const u = (state.users || []).find((x) => x.id === Number(btn.dataset.acctPerm));
        if (u) openPermissionModal(container, state, u);
      });
    });
    container.querySelectorAll('[data-acct-reset]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const u = (state.users || []).find((x) => x.id === Number(btn.dataset.acctReset));
        if (u) openResetPassword(container, state, u);
      });
    });
    container.querySelectorAll('[data-acct-reclaim]').forEach((btn) => {
      btn.addEventListener('click', () => {
        if (btn.disabled) return;
        const u = (state.users || []).find((x) => x.id === Number(btn.dataset.acctReclaim));
        if (u) openHandover(container, state, { mode: 'reclaim', fromId: u.id });
      });
    });
    container.querySelectorAll('[data-acct-delete]').forEach((btn) => {
      btn.addEventListener('click', () => {
        if (btn.disabled) return;
        const u = (state.users || []).find((x) => x.id === Number(btn.dataset.acctDelete));
        if (u) deleteAccount(container, state, u);
      });
    });
    container.querySelectorAll('[data-team-edit]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const t = (state.teams || []).find((x) => x.id === Number(btn.dataset.teamEdit));
        if (t) openTeamForm(container, state, t);
      });
    });
    container.querySelectorAll('[data-team-delete]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const t = (state.teams || []).find((x) => x.id === Number(btn.dataset.teamDelete));
        if (t) deleteTeam(container, state, t);
      });
    });
  }

  /* ------------------------------------------------------------------ */
  /* 业务权限勾选                                                       */
  /* ------------------------------------------------------------------ */
  function permGridHTML(perms) {
    const items = permissionItems();
    return `<div class="perm-head">
        <span>业务账户权限项</span>
        <span class="perm-head-actions">
          <button type="button" class="set-action-link" data-perm-all="1">全部开启</button>
          <button type="button" class="set-action-link" data-perm-all="0">全部关闭</button>
        </span>
      </div>
      <div class="perm-grid">${items.map((it) => `
        <label class="perm-item">
          <input type="checkbox" data-perm-key="${esc(it.key)}" ${perms[it.key] ? 'checked' : ''}>
          <span class="perm-item-main"><strong>${esc(it.label)}</strong><small>${esc(it.description)}</small></span>
        </label>`).join('')}</div>
      <p class="perm-note">${icon('shield', 13)} 以上权限只在“本人负责的客户”范围内生效；查看其他业务账户客户、转交客户、删除后恢复、账号管理始终仅管理员可用。</p>`;
  }

  function bindPermGrid(el) {
    el.querySelectorAll('[data-perm-all]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const on = btn.dataset.permAll === '1';
        el.querySelectorAll('[data-perm-key]').forEach((cb) => { cb.checked = on; });
      });
    });
  }

  function readPermGrid(el) {
    const out = {};
    el.querySelectorAll('[data-perm-key]').forEach((cb) => { out[cb.dataset.permKey] = !!cb.checked; });
    return out;
  }

  /* ------------------------------------------------------------------ */
  /* 新增 / 编辑账号                                                    */
  /* ------------------------------------------------------------------ */
  function openAccountForm(container, state, user) {
    if (!isAdmin()) { CRM.ui.toast('只有管理员可以管理账号', 'warning'); return; }
    const isEdit = !!user;
    const teams = (state.teams || []).map((t) => option(t.id, t.name, isEdit ? user.team_id : state.filters.team_id)).join('');
    const isStaffRole = !isEdit || user.role === 'staff';
    const perms = isEdit ? (user.permissions || defaultPermissions()) : defaultPermissions();
    const body = `<form id="acct-form" class="set-form" autocomplete="off">
      ${isEdit ? '' : `<div class="form-field"><label class="form-label">登录账号 <span class="req">*</span></label><input class="input" name="username" required minlength="3" maxlength="32" pattern="[a-zA-Z0-9_]{3,32}" placeholder="3-32 位字母、数字或下划线"><div class="form-hint">登录账号创建后不可修改</div></div>`}
      <div class="form-field"><label class="form-label">姓名 <span class="req">*</span></label><input class="input" name="name" required maxlength="50" value="${esc(isEdit ? user.name : '')}" placeholder="账号使用人真实姓名"></div>
      <div class="form-field"><label class="form-label">账号类型 <span class="req">*</span></label><select class="select" name="role" id="acct-form-role" ${isEdit && user.id === (CRM.store.user || {}).id ? 'disabled' : ''}>${option('staff', '业务账户', isEdit ? user.role : 'staff')}${option('admin', '管理员', isEdit ? user.role : '')}</select><div class="form-hint">业务账户仅可查看本人负责客户；管理员拥有全部权限</div></div>
      <div class="form-field"><label class="form-label">所属团队</label><select class="select" name="team_id">${option('', '不指定 / 未分组', isEdit ? user.team_id : '')}${teams}</select><div class="form-hint">团队仅用于分组与统计，不产生跨账号数据权限</div></div>
      ${isEdit ? `<div class="form-field"><label class="form-label">账号状态</label><select class="select" name="status">${option('active', '启用', user.status)}${option('disabled', '停用', user.status)}</select></div>` : ''}
      ${isEdit ? '' : `<div class="form-field"><label class="form-label">初始密码 <span class="req">*</span></label><input class="input" type="password" name="password" required minlength="8" autocomplete="new-password" placeholder="至少 8 个字符"><div class="form-hint">请通过安全渠道告知使用人，登录后可自行修改</div></div>`}
      <div class="form-field"><label class="form-label">手机号</label><input class="input" name="phone" maxlength="30" value="${esc(isEdit ? (user.phone || '') : '')}" placeholder="选填"></div>
      <div class="form-field full"><label class="form-label">邮箱</label><input class="input" type="email" name="email" maxlength="120" value="${esc(isEdit ? (user.email || '') : '')}" placeholder="选填"></div>
      <div class="form-field full" id="acct-perm-block"${isStaffRole ? '' : ' hidden'}>${permGridHTML(perms)}</div>
      <div class="set-form-hint">${isEdit
        ? '停用账号后该用户无法登录，历史客户与跟进记录仍保留，可在“回收客户”中把客户转给其他业务账户。'
        : '业务账户创建后只能看到本人负责的客户；权限项可随时在账号管理中调整。'}</div>
    </form>`;
    const footer = `<button type="button" class="btn btn-secondary" data-cancel>取消</button>
      <button type="button" class="btn btn-primary" data-save>${isEdit ? '保存修改' : '创建账号'}</button>`;
    return CRM.ui.modal({
      title: isEdit ? '编辑账号' : '新增账号',
      subtitle: isEdit ? `${user.name} · @${user.username}` : '创建管理员或业务账户，并配置数据范围与权限',
      size: 'lg',
      body,
      footer,
      onMount: (el, close) => {
        const form = el.querySelector('#acct-form');
        const roleSelect = el.querySelector('#acct-form-role');
        const permBlock = el.querySelector('#acct-perm-block');
        bindPermGrid(el);
        roleSelect.addEventListener('change', () => {
          permBlock.hidden = roleSelect.value !== 'staff';
        });
        el.querySelector('[data-cancel]').addEventListener('click', close);
        el.querySelector('[data-save]').addEventListener('click', async () => {
          const d = CRM.ui.formToObject(form);
          if (!d.name) { CRM.ui.fieldError(form, '请填写姓名'); return; }
          if (!isEdit && !d.username) { CRM.ui.fieldError(form, '请填写登录账号'); return; }
          if (!isEdit && (!d.password || d.password.length < 8)) { CRM.ui.fieldError(form, '初始密码至少需要 8 个字符'); return; }
          const payload = {
            name: d.name,
            role: d.role || 'staff',
            team_id: d.team_id ? Number(d.team_id) : null,
            phone: d.phone || '',
            email: d.email || ''
          };
          if (payload.role === 'staff') payload.permissions = readPermGrid(el);
          if (isEdit) {
            payload.status = d.status || user.status;
          } else {
            payload.username = d.username;
            payload.password = d.password;
          }
          const saveBtn = el.querySelector('[data-save]');
          saveBtn.disabled = true;
          try {
            if (isEdit) {
              await CRM.api.put('/api/users/' + user.id, payload);
              CRM.ui.toast('账号信息已更新', 'success');
            } else {
              await CRM.api.post('/api/users', payload);
              CRM.ui.toast('账号已创建', 'success');
            }
            close();
            const meta = await CRM.api.get('/api/meta').catch(() => null);
            if (meta) CRM.store.meta = meta;
            await refresh(container, state);
          } catch (err) {
            CRM.ui.notifyError(err);
            CRM.ui.fieldError(form, err.message || '保存失败');
            saveBtn.disabled = false;
          }
        });
        form.addEventListener('submit', (e) => e.preventDefault());
      }
    });
  }

  /* ------------------------------------------------------------------ */
  /* 权限配置                                                           */
  /* ------------------------------------------------------------------ */
  function openPermissionModal(container, state, user) {
    if (!isAdmin() || user.role === 'admin') return;
    const perms = user.permissions || defaultPermissions();
    return CRM.ui.modal({
      title: '配置业务账户权限',
      subtitle: `${user.name}（@${user.username}） · 仅作用于本人负责的客户`,
      size: 'md',
      body: `<form id="acct-perm-form" class="set-form">${permGridHTML(perms)}</form>`,
      footer: `<button type="button" class="btn btn-secondary" data-cancel>取消</button>
        <button type="button" class="btn btn-primary" data-save>保存权限</button>`,
      onMount: (el, close) => {
        bindPermGrid(el);
        el.querySelector('[data-cancel]').addEventListener('click', close);
        el.querySelector('[data-save]').addEventListener('click', async () => {
          const btn = el.querySelector('[data-save]');
          btn.disabled = true;
          try {
            await CRM.api.put('/api/users/' + user.id + '/permissions', { permissions: readPermGrid(el) });
            CRM.ui.toast('业务账户权限已更新', 'success');
            close();
            await refresh(container, state);
          } catch (err) {
            CRM.ui.notifyError(err);
            btn.disabled = false;
          }
        });
      }
    });
  }

  /* ------------------------------------------------------------------ */
  /* 重置密码                                                           */
  /* ------------------------------------------------------------------ */
  function openResetPassword(container, state, user) {
    if (!isAdmin()) return;
    const body = `<form id="acct-reset-form" class="set-form" autocomplete="off">
      <div class="form-field full"><label class="form-label">目标账号</label><input class="input" value="${esc(user.name)}（@${esc(user.username)}）" disabled></div>
      <div class="form-field full"><label class="form-label">新密码 <span class="req">*</span></label><input class="input" type="password" name="password" required minlength="8" autocomplete="new-password" placeholder="至少 8 个字符"><div class="form-hint">重置后该账号在其他设备上的登录会失效，需要重新登录；操作写入审计日志</div></div>
    </form>`;
    return CRM.ui.modal({
      title: '重置账号密码',
      subtitle: `${user.name} · ${user.role_label || ''}`,
      size: 'sm',
      body,
      footer: `<button type="button" class="btn btn-secondary" data-cancel>取消</button>
        <button type="button" class="btn btn-primary" data-save>重置密码</button>`,
      onMount: (el, close) => {
        const form = el.querySelector('#acct-reset-form');
        el.querySelector('[data-cancel]').addEventListener('click', close);
        el.querySelector('[data-save]').addEventListener('click', async () => {
          const d = CRM.ui.formToObject(form);
          if (!d.password || d.password.length < 8) { CRM.ui.fieldError(form, '新密码至少需要 8 个字符'); return; }
          const btn = el.querySelector('[data-save]');
          btn.disabled = true;
          try {
            await CRM.api.post('/api/users/' + user.id + '/reset-password', { password: d.password });
            CRM.ui.toast('密码已重置，该账号需要重新登录', 'success');
            close();
          } catch (err) {
            CRM.ui.notifyError(err);
            CRM.ui.fieldError(form, err.message || '重置失败');
            btn.disabled = false;
          }
        });
        form.addEventListener('submit', (e) => e.preventDefault());
      }
    });
  }

  /* ------------------------------------------------------------------ */
  /* 删除（停用）账号                                                   */
  /* ------------------------------------------------------------------ */
  async function deleteAccount(container, state, user) {
    const ok = await CRM.ui.confirm({
      title: '停用并删除账号',
      message: `确认停用并删除「${user.name}」（@${user.username}）？`,
      detail: '该账号将无法登录；历史客户、跟进记录、任务与审计日志都会保留。其名下客户可在“回收客户”中转交。',
      confirmText: '停用并删除',
      danger: true
    });
    if (!ok) return;
    try {
      const res = await CRM.api.del('/api/users/' + user.id);
      CRM.ui.toast(res.message || '账号已停用', 'success');
      const meta = await CRM.api.get('/api/meta').catch(() => null);
      if (meta) CRM.store.meta = meta;
      await refresh(container, state);
    } catch (err) {
      CRM.ui.notifyError(err);
    }
  }

  /* ------------------------------------------------------------------ */
  /* 团队新增 / 编辑 / 删除                                             */
  /* ------------------------------------------------------------------ */
  function openTeamForm(container, state, team) {
    if (!isAdmin()) return;
    const isEdit = !!team;
    const leaders = (state.users || []).filter((u) => u.role === 'staff' && u.status === 'active');
    const leaderOptions = leaders.map((u) => option(u.id, `${u.name}（@${u.username}）`, isEdit ? team.leader_id : '')).join('');
    const body = `<form id="acct-team-form" class="set-form" autocomplete="off">
      <div class="form-field"><label class="form-label">团队名称 <span class="req">*</span></label><input class="input" name="name" required maxlength="50" value="${esc(isEdit ? team.name : '')}" placeholder="例如：美西销售一组"></div>
      <div class="form-field"><label class="form-label">组长（展示用）</label><select class="select" name="leader_id">${option('', '暂不指定', isEdit ? (team.leader_id || '') : '')}${leaderOptions}</select><div class="form-hint">组长只是团队内的展示标识，不额外获得数据权限</div></div>
      <div class="form-field full"><label class="form-label">团队说明</label><textarea class="textarea" name="description" maxlength="500" rows="3" placeholder="负责的航线、口岸或客户性质">${esc(isEdit ? (team.description || '') : '')}</textarea></div>
    </form>`;
    return CRM.ui.modal({
      title: isEdit ? '编辑团队' : '新增团队',
      subtitle: isEdit ? team.name : '团队用于账号分组与报表统计',
      size: 'md',
      body,
      footer: `<button type="button" class="btn btn-secondary" data-cancel>取消</button>
        <button type="button" class="btn btn-primary" data-save>${isEdit ? '保存修改' : '创建团队'}</button>`,
      onMount: (el, close) => {
        const form = el.querySelector('#acct-team-form');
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
            const meta = await CRM.api.get('/api/meta').catch(() => null);
            if (meta) CRM.store.meta = meta;
            await refresh(container, state);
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

  async function deleteTeam(container, state, team) {
    const ok = await CRM.ui.confirm({
      title: '删除团队',
      message: `确认删除团队「${team.name}」？`,
      detail: '团队下没有成员和客户时才允许删除，历史数据不会丢失。',
      confirmText: '删除团队',
      danger: true
    });
    if (!ok) return;
    try {
      await CRM.api.del('/api/teams/' + team.id);
      CRM.ui.toast('团队已删除', 'success');
      const meta = await CRM.api.get('/api/meta').catch(() => null);
      if (meta) CRM.store.meta = meta;
      await refresh(container, state);
    } catch (err) {
      CRM.ui.notifyError(err);
    }
  }

  /* ------------------------------------------------------------------ */
  /* 客户分配 / 离职回收                                                */
  /* ------------------------------------------------------------------ */
  function openHandover(container, state, options) {
    options = options || {};
    if (!isAdmin()) { CRM.ui.toast('只有管理员可以分配客户', 'warning'); return; }
    const activeStaff = (state.users || []).filter((u) => u.role === 'staff' && u.status === 'active');
    const disabledStaff = (state.users || []).filter((u) => u.status !== 'active');
    if (!activeStaff.length) {
      CRM.ui.toast('暂无启用状态的业务账户，无法分配客户', 'warning');
      return;
    }
    let mode = options.mode === 'reclaim' ? 'reclaim' : 'transfer';
    let selectedCustomer = null;
    let searchResults = [];

    const targetOptions = activeStaff.map((u) => `<option value="${u.id}">${esc(u.name)}（@${esc(u.username)}）</option>`).join('');
    const presetFrom = options.fromId ? String(options.fromId) : '';
    const fromCandidates = (state.users || []).filter((u) => Number(u.customer_count) > 0);
    const fromOptions = fromCandidates.map((u) => `<option value="${u.id}"${String(u.id) === presetFrom ? ' selected' : ''}>${esc(u.name)}（${num(u.customer_count)} 家${u.status !== 'active' ? ' · 已停用' : ''}）</option>`).join('');

    const body = `<div class="team-modal-tabs">
        <button type="button" class="modal-tab${mode === 'transfer' ? ' is-active' : ''}" data-mode="transfer">转交单个客户</button>
        <button type="button" class="modal-tab${mode === 'reclaim' ? ' is-active' : ''}" data-mode="reclaim">离职账号客户回收</button>
      </div>

      <div class="team-modal-panel" data-panel="transfer"${mode === 'transfer' ? '' : ' hidden'}>
        <div class="form-field">
          <label class="form-label">搜索客户 <span class="req">*</span></label>
          <div class="acct-search-wrap">
            <span class="acct-search-icon">${icon('search', 16)}</span>
            <input class="input" id="acct-cust-search" placeholder="输入公司名称 / 联系人 / 电话搜索全部客户" autocomplete="off">
          </div>
          <div class="team-customer-results" id="acct-customer-results">
            <div class="team-customer-hint">管理员可搜索全部账号名下的客户，选中后再选择接收人</div>
          </div>
        </div>
        <div class="form-grid" style="margin-top:14px">
          <div class="form-field">
            <label class="form-label">接收人 <span class="req">*</span></label>
            <select class="select" id="acct-transfer-owner">${targetOptions}</select>
            <div class="form-hint">接收人必须是启用状态的业务账户</div>
          </div>
          <div class="form-field">
            <label class="form-label">转交原因</label>
            <input class="input" id="acct-transfer-reason" maxlength="500" placeholder="选填，例如：客户区域调整">
          </div>
        </div>
      </div>

      <div class="team-modal-panel" data-panel="reclaim"${mode === 'reclaim' ? '' : ' hidden'}>
        ${fromCandidates.length ? `
        <div class="form-grid">
          <div class="form-field">
            <label class="form-label">原负责人 <span class="req">*</span></label>
            <select class="select" id="acct-reclaim-from">${fromOptions}</select>
            <div class="form-hint">选择停用 / 离职账号，把其名下全部客户转给接收人</div>
          </div>
          <div class="form-field">
            <label class="form-label">接收人 <span class="req">*</span></label>
            <select class="select" id="acct-reclaim-to">${targetOptions}</select>
            <div class="form-hint">接收人必须是启用状态的业务账户</div>
          </div>
          <div class="form-field full">
            <label class="form-label">回收原因</label>
            <input class="input" id="acct-reclaim-reason" maxlength="500" placeholder="选填，默认：离职账户客户回收">
          </div>
        </div>
        <div class="team-reclaim-note">${icon('alertCircle', 14)} 该操作会把原负责人名下全部客户批量转交；历史跟进、阶段变化与转交记录都会完整保留，可追溯。</div>
        <div id="acct-reclaim-result"></div>` : `<div class="team-reclaim-empty">${icon('checkCircle', 18)} 当前没有可回收的客户。</div>`}
      </div>`;

    const footer = `<button type="button" class="btn btn-secondary" data-cancel>取消</button>
      <button type="button" class="btn btn-primary" id="acct-handover-submit">${mode === 'transfer' ? '转交客户' : '执行回收'}</button>`;

    return CRM.ui.modal({
      title: '客户分配 / 回收',
      subtitle: '客户始终归属于具体业务账户；管理员可跨账号调整',
      size: 'lg',
      body,
      footer,
      onMount: (el, close) => {
        const submitBtn = el.querySelector('#acct-handover-submit');
        const resultsEl = el.querySelector('#acct-customer-results');
        const searchInput = el.querySelector('#acct-cust-search');
        const transferOwner = el.querySelector('#acct-transfer-owner');
        const fromSelect = el.querySelector('#acct-reclaim-from');
        const toSelect = el.querySelector('#acct-reclaim-to');
        const tabs = el.querySelectorAll('.modal-tab');
        const panels = el.querySelectorAll('.team-modal-panel');

        function updateSubmitState() {
          if (mode === 'transfer') {
            submitBtn.textContent = '转交客户';
            submitBtn.disabled = !selectedCustomer || !transferOwner || !transferOwner.value;
          } else {
            submitBtn.textContent = '执行回收';
            submitBtn.disabled = !fromCandidates.length || !fromSelect || !fromSelect.value || !toSelect || !toSelect.value;
          }
        }

        function switchMode(next) {
          mode = next;
          tabs.forEach((t) => t.classList.toggle('is-active', t.dataset.mode === next));
          panels.forEach((p) => { p.hidden = p.dataset.panel !== next; });
          updateSubmitState();
        }
        tabs.forEach((tab) => tab.addEventListener('click', () => switchMode(tab.dataset.mode)));

        const search = async () => {
          const keyword = searchInput.value.trim();
          if (!keyword) {
            resultsEl.className = 'team-customer-results';
            resultsEl.innerHTML = '<div class="team-customer-hint">输入关键词搜索全部客户，选中后再选择接收人</div>';
            return;
          }
          resultsEl.className = 'team-customer-results';
          resultsEl.innerHTML = '<div class="team-customer-hint">搜索中…</div>';
          try {
            const data = await CRM.api.get('/api/customers', { search: keyword, page_size: 12 });
            searchResults = data.customers || [];
            if (!searchResults.length) {
              resultsEl.innerHTML = '<div class="team-customer-hint">没有找到匹配的客户，请更换关键词</div>';
              return;
            }
            resultsEl.className = 'team-customer-results has-items';
            resultsEl.innerHTML = searchResults.map((c) => `
              <button type="button" class="team-customer-item${selectedCustomer && selectedCustomer.id === c.id ? ' is-selected' : ''}" data-cust-id="${c.id}">
                <span class="team-customer-main">
                  <strong>${esc(c.company_name)}</strong>
                  <span class="team-customer-sub">${esc(c.code || '')} ${CRM.ui.typeBadge(c.customer_type)} ${CRM.ui.stageBadge(c.stage)}</span>
                </span>
                <span class="team-customer-owner">负责人：${esc(c.owner_name || '—')}</span>
              </button>`).join('');
            resultsEl.querySelectorAll('[data-cust-id]').forEach((btn) => {
              btn.addEventListener('click', () => {
                const id = Number(btn.dataset.custId);
                selectedCustomer = searchResults.find((c) => c.id === id) || null;
                resultsEl.querySelectorAll('.team-customer-item').forEach((b) => {
                  b.classList.toggle('is-selected', Number(b.dataset.custId) === id);
                });
                updateSubmitState();
              });
            });
          } catch (err) {
            resultsEl.innerHTML = `<div class="team-customer-hint">${esc(err.message || '搜索失败，请稍后重试')}</div>`;
          }
        };
        if (searchInput) searchInput.addEventListener('input', CRM.ui.debounce(search, 320));
        if (transferOwner) transferOwner.addEventListener('change', updateSubmitState);
        if (fromSelect) fromSelect.addEventListener('change', updateSubmitState);
        if (toSelect) toSelect.addEventListener('change', updateSubmitState);
        el.querySelector('[data-cancel]').addEventListener('click', close);

        submitBtn.addEventListener('click', async () => {
          if (mode === 'transfer') {
            if (!selectedCustomer) { CRM.ui.toast('请先搜索并选择要转交的客户', 'warning'); return; }
            const toId = Number(transferOwner.value);
            const toMember = activeStaff.find((u) => u.id === toId);
            if (!toId || !toMember) { CRM.ui.toast('请选择接收人', 'warning'); return; }
            if (selectedCustomer.owner_id === toId) { CRM.ui.toast('接收人与当前负责人相同', 'warning'); return; }
            const reason = (el.querySelector('#acct-transfer-reason').value || '').trim();
            const ok = await CRM.ui.confirm({
              title: '确认转交客户',
              message: `确认将「${selectedCustomer.company_name}」转交给「${toMember.name}」？`,
              detail: '转交后客户历史跟进与转交记录完整保留，原负责人将无法再查看该客户。',
              confirmText: '确认转交'
            });
            if (!ok) return;
            submitBtn.disabled = true;
            try {
              const res = await CRM.api.post('/api/customers/' + selectedCustomer.id + '/transfer', {
                to_owner_id: toId,
                reason: reason
              });
              CRM.ui.toast(res.message || '客户已转交', 'success');
              close();
              await refresh(container, state);
            } catch (err) {
              CRM.ui.notifyError(err);
              submitBtn.disabled = false;
            }
          } else {
            const fromId = Number(fromSelect.value);
            const toId = Number(toSelect.value);
            const fromMember = fromCandidates.find((u) => u.id === fromId);
            const toMember = activeStaff.find((u) => u.id === toId);
            if (!fromMember) { CRM.ui.toast('请选择原负责人', 'warning'); return; }
            if (!toMember) { CRM.ui.toast('请选择接收人', 'warning'); return; }
            if (fromId === toId) { CRM.ui.toast('接收人不能是原负责人', 'warning'); return; }
            const reason = (el.querySelector('#acct-reclaim-reason').value || '').trim();
            const ok = await CRM.ui.confirm({
              title: '确认客户回收',
              message: `确认将「${fromMember.name}」名下 ${num(fromMember.customer_count)} 个客户回收并转交给「${toMember.name}」？`,
              detail: '该操作会批量转交客户，历史跟进与转交记录完整保留，可追溯。',
              confirmText: '确认回收',
              danger: true
            });
            if (!ok) return;
            submitBtn.disabled = true;
            try {
              const res = await CRM.api.post('/api/customers/reclaim', {
                from_user_id: fromId,
                to_owner_id: toId,
                reason: reason
              });
              CRM.ui.toast(res.message || `已回收 ${res.count || 0} 个客户`, 'success');
              const resultEl = el.querySelector('#acct-reclaim-result');
              if (resultEl) {
                resultEl.innerHTML = `<div class="team-result-success">回收完成：已将 <strong>${num(res.count)}</strong> 个客户转交给 ${esc(toMember.name)}，历史记录完整保留。</div>`;
              }
              await refresh(container, state);
            } catch (err) {
              CRM.ui.notifyError(err);
              submitBtn.disabled = false;
            }
          }
        });

        updateSubmitState();
      }
    });
  }

  /* ------------------------------------------------------------------ */
  /* 页面注册                                                           */
  /* ------------------------------------------------------------------ */
  CRM.pages.accounts = {
    title: '账号管理',
    subtitle: '管理员账户与业务账户、密码与权限配置',
    async render(container) {
      if (!isAdmin()) {
        container.innerHTML = CRM.ui.emptyState({
          icon: 'lock', title: '仅管理员可访问', description: '业务账户只能查看本人负责的客户数据。'
        });
        return;
      }
      const state = {
        users: [],
        teams: [],
        filters: { search: '', role: '', team_id: '', status: '' }
      };
      container.innerHTML = headerHTML() + '<div class="acct-body" id="acct-body">' + CRM.ui.skeleton(4) + '</div>';
      const handover = container.querySelector('#acct-handover');
      if (handover) handover.addEventListener('click', () => openHandover(container, state));
      const newBtn = container.querySelector('#acct-new');
      if (newBtn) newBtn.addEventListener('click', () => openAccountForm(container, state, null));
      await refresh(container, state);
      // 支持 #/accounts?new=1 深链
      if (CRM.router.current && CRM.router.current.query && CRM.router.current.query.new === '1') {
        openAccountForm(container, state, null);
      }
    }
  };
})();
