/* =========================================================================
 * 客户管理模块（FE2）
 * 路由：#/customers（列表）、#/customers/:id（详情）
 * 依赖：core.js 提供的 CRM.api / CRM.ui / CRM.store / CRM.router 契约
 * 说明：本文件只负责客户列表、详情、新建/编辑、转交、删除、回收站、
 *       Excel 导入向导与导出；所有数据均来自后端 API，不使用静态假数据。
 * ========================================================================= */
(function () {
  'use strict';

  const CRM = (window.CRM = window.CRM || {});
  CRM.pages = CRM.pages || {};

  /* ---------------------------------------------------------------------
   * 基础工具
   * ------------------------------------------------------------------- */
  const esc = (v) => (CRM.ui && CRM.ui.esc ? CRM.ui.esc(v == null ? '' : String(v)) : String(v == null ? '' : v));
  const DASH = '<span class="cust-dash">—</span>';
  const FALLBACK_DEV_STAGES = ['待联系', '已联系', '需求确认', '已报价', '暂缓开发', '已流失'];
  const FALLBACK_COOP_STAGES = ['试单中', '稳定合作', '暂停合作', '已终止'];
  const FALLBACK_STAGES = FALLBACK_DEV_STAGES.concat(FALLBACK_COOP_STAGES);
  const ROLE_LABELS = { admin: '管理员', staff: '业务账户' };

  function meta() {
    return (CRM.store && CRM.store.meta) || {};
  }
  function me() {
    return (CRM.store && CRM.store.user) || meta().user || {};
  }
  function currentRole() {
    return me().role || 'staff';
  }
  function isAdmin() {
    return currentRole() === 'admin';
  }
  function can(flag) {
    const perms = meta().permissions || {};
    return perms[flag] !== false;
  }
  function stageList() {
    const list = meta().stages;
    return Array.isArray(list) && list.length ? list : FALLBACK_STAGES;
  }
  function typeList() {
    const list = meta().customer_types;
    return Array.isArray(list) && list.length ? list : ['直客', '同行'];
  }
  /** 合作状态：未合作（走开发流程）/ 已合作（走经营跟进） */
  function coopList() {
    const list = meta().cooperation_statuses;
    return Array.isArray(list) && list.length ? list : ['未合作', '已合作'];
  }
  function healthList() {
    const list = meta().coop_health;
    return Array.isArray(list) && list.length ? list : ['良好', '正常', '预警', '流失风险'];
  }
  function devStages() {
    const list = meta().dev_stages;
    return Array.isArray(list) && list.length ? list : FALLBACK_DEV_STAGES;
  }
  function coopStages() {
    const list = meta().coop_stages;
    return Array.isArray(list) && list.length ? list : FALLBACK_COOP_STAGES;
  }
  /** 某合作状态下的合法阶段清单（阶段与合作状态必须同时成立） */
  function stagesOf(status) {
    const list = status === '已合作' ? coopStages() : devStages();
    return list.length ? list : stageList();
  }
  function defaultStage(status) {
    const map = meta().default_stage_by_status || {};
    if (map[status]) return map[status];
    return stagesOf(status)[0] || '待联系';
  }
  function profile() {
    return CRM.profile || {};
  }
  function carrierList() {
    const list = meta().carriers;
    return Array.isArray(list) && list.length ? list : ['MATSON', 'CMA CGM', 'COSCO', 'OOCL', 'ONE', 'EVERGREEN', 'HAPAG-LLOYD', 'ZIM', 'MSC', 'MAERSK', '其他'];
  }
  function valueServiceList() {
    const list = meta().value_services;
    return Array.isArray(list) && list.length ? list : ['报关', '拖车', '仓储', '保险', '目的港清关', '派送', '贴标换标'];
  }
  function freight() {
    return CRM.freight || {};
  }
  function levelList() {
    const list = meta().customer_levels;
    return Array.isArray(list) && list.length ? list : ['普通', '重点'];
  }
  function methodList() {
    const list = meta().follow_methods;
    return Array.isArray(list) && list.length ? list : ['电话', '微信', '邮件', '面谈', '其他'];
  }
  function sourceNames() {
    return (meta().sources || []).filter((s) => s && s.active !== 0 && s.active !== false).map((s) => s.name);
  }
  function teamOptions() {
    return meta().teams || [];
  }
  function todayStr() {
    return (CRM.store && CRM.store.today) || meta().today || '';
  }
  function fmtDT(v) {
    if (!v) return '';
    return CRM.ui && CRM.ui.formatDateTime ? CRM.ui.formatDateTime(v) : String(v).slice(0, 16);
  }
  function fmtDate(v) {
    if (!v) return '';
    return CRM.ui && CRM.ui.formatDate ? CRM.ui.formatDate(v) : String(v).slice(0, 10);
  }
  function fmtNum(v) {
    if (v == null || v === '') return '0';
    return CRM.ui && CRM.ui.formatNumber ? CRM.ui.formatNumber(v) : String(v);
  }
  function dateText(v) {
    return v ? esc(fmtDate(v)) : DASH;
  }
  function dateTimeText(v) {
    return v ? esc(fmtDT(v)) : DASH;
  }
  function relText(v) {
    if (!v) return '';
    return CRM.ui && CRM.ui.formatRelative ? CRM.ui.formatRelative(v) : fmtDT(v);
  }
  function toInputDT(v) {
    return v ? String(v).replace(' ', 'T').slice(0, 16) : '';
  }
  function isOverdueDate(v) {
    return !!v && !!todayStr() && String(v).slice(0, 10) < todayStr();
  }
  function isTodayDate(v) {
    return !!v && !!todayStr() && String(v).slice(0, 10) === todayStr();
  }
  function serverNowInput() {
    const st = meta().server_time;
    if (st) return String(st).replace(' ', 'T').slice(0, 16);
    const d = new Date();
    const p = (n) => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`;
  }
  function fileSize(bytes) {
    if (!bytes && bytes !== 0) return '—';
    if (bytes < 1024) return bytes + ' B';
    if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB';
    return (bytes / 1024 / 1024).toFixed(2) + ' MB';
  }
  function val(v) {
    return v == null || v === '' ? DASH : esc(v);
  }
  function optionTags(list, selected, placeholder) {
    const out = [];
    const sel = selected == null ? '' : String(selected);
    if (placeholder != null) out.push(`<option value=""${sel === '' ? ' selected' : ''}>${esc(placeholder)}</option>`);
    (list || []).forEach((item) => {
      const value = typeof item === 'string' ? item : item.value;
      const label = typeof item === 'string' ? item : item.label;
      out.push(`<option value="${esc(value)}"${String(value) === sel ? ' selected' : ''}>${esc(label)}</option>`);
    });
    return out.join('');
  }
  function $(id) {
    return document.getElementById(id);
  }
  function pick(scope, id) {
    if (scope && scope.querySelector) {
      const found = scope.querySelector('#' + id);
      if (found) return found;
    }
    return $(id);
  }
  /* core.js 在 onMount 时弹窗内容已挂载，直接执行绑定，避免 rAF 节流导致首次点击失效 */
  function defer(fn) {
    if (typeof fn !== 'function') return;
    fn();
  }

  /* ---------------- 本地图标（不依赖 core 图标名） ---------------- */
  const ICON_PATHS = {
    search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.2-3.2"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    upload: '<path d="M12 16V4"/><path d="m7 9 5-5 5 5"/><path d="M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3"/>',
    download: '<path d="M12 4v12"/><path d="m7 11 5 5 5-5"/><path d="M4 20h16"/>',
    refresh: '<path d="M20 11a8 8 0 1 0-2.3 5.7"/><path d="M20 4v7h-7"/>',
    trash: '<path d="M4 7h16"/><path d="M9 7V5h6v2"/><path d="M6 7l1 13h10l1-13"/>',
    edit: '<path d="M4 20h4l10-10-4-4L4 16v4Z"/><path d="m13 7 4 4"/>',
    transfer: '<path d="M4 8h13"/><path d="m14 5 3 3-3 3"/><path d="M20 16H7"/><path d="m10 13-3 3 3 3"/>',
    back: '<path d="M19 12H5"/><path d="m11 18-6-6 6-6"/>',
    close: '<path d="m6 6 12 12M18 6 6 18"/>',
    file: '<path d="M14 3H6a1 1 0 0 0-1 1v16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V8Z"/><path d="M14 3v5h5"/>',
    alert: '<path d="M12 4 2.5 20h19L12 4Z"/><path d="M12 9v5"/><path d="M12 17.5v.5"/>',
    check: '<path d="m5 12 5 5L20 6"/>',
    users: '<circle cx="9" cy="8" r="3"/><path d="M3 20v-1a5 5 0 0 1 5-5h2a5 5 0 0 1 5 5v1"/><path d="M16 5a3 3 0 0 1 0 6"/><path d="M21 20v-1a4 4 0 0 0-2.5-3.7"/>',
    truck: '<path d="M2 7h11v9H2z"/><path d="M13 10h4l4 4v2h-8z"/><circle cx="6" cy="18" r="1.6"/><circle cx="17" cy="18" r="1.6"/>',
    clock: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7v5l3.5 2"/>',
    restore: '<path d="M3 12a9 9 0 1 0 3-6.7"/><path d="M3 4v5h5"/>',
    eye: '<path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12Z"/><circle cx="12" cy="12" r="3"/>',
    external: '<path d="M14 4h6v6"/><path d="M20 4 11 13"/><path d="M19 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1h5"/>',
    arrowRight: '<path d="M4 12h15"/><path d="m13 6 6 6-6 6"/>',
    chevronLeft: '<path d="m14 6-6 6 6 6"/>',
    chevronRight: '<path d="m10 6 6 6-6 6"/>',
    xlsx: '<path d="M14 3H6a1 1 0 0 0-1 1v16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V8Z"/><path d="M14 3v5h5"/><path d="m9 13 6 5"/><path d="m15 13-6 5"/>',
    user: '<path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/>',
    target: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1"/>',
    dot: '<circle cx="12" cy="12" r="3"/>'
  };
  function ic(name, size) {
    const path = ICON_PATHS[name] || ICON_PATHS.dot;
    const s = size || 16;
    return `<svg class="cust-ic" width="${s}" height="${s}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${path}</svg>`;
  }

  /* ---------------- Badge / 头像（基于 CRM.ui，带降级） ---------------- */
  function typeBadge(t) {
    if (t && CRM.ui && CRM.ui.typeBadge) return CRM.ui.typeBadge(t);
    return `<span class="badge ${t === '直客' ? 'badge-green' : 'badge-blue'}">${esc(t || '—')}</span>`;
  }
  function coopBadge(status) {
    if (profile().coopBadge) return profile().coopBadge(status);
    const value = status || '未合作';
    return `<span class="badge ${value === '已合作' ? 'badge-coop' : 'badge-dev'}">${esc(value)}</span>`;
  }
  function healthBadge(health) {
    if (profile().healthBadge) return profile().healthBadge(health);
    return health ? `<span class="badge badge-gray">${esc(health)}</span>` : DASH;
  }
  function volumeText(c) {
    return freight().volumeText ? freight().volumeText(c) : DASH;
  }
  function gpText(c) {
    return freight().gpText ? freight().gpText(c) : DASH;
  }
  function money(v, currency) {
    return CRM.money ? CRM.money(v, currency) : String(v || 0);
  }
  function levelBadge(l) {
    if (l && CRM.ui && CRM.ui.levelBadge) return CRM.ui.levelBadge(l);
    return `<span class="badge ${l === '重点' ? 'badge-amber' : 'badge-gray'}">${esc(l || '普通')}</span>`;
  }
  function stageBadge(s) {
    if (s && CRM.ui && CRM.ui.stageBadge) return CRM.ui.stageBadge(s);
    return `<span class="badge badge-blue">${esc(s || '—')}</span>`;
  }
  function taskBadge(s) {
    if (s && CRM.ui && CRM.ui.taskBadge) return CRM.ui.taskBadge(s);
    return `<span class="badge badge-gray">${esc(s || '—')}</span>`;
  }
  function avatar(name, size) {
    if (CRM.ui && CRM.ui.avatar) return CRM.ui.avatar(name || '—', size || 32);
    return `<span class="avatar cust-avatar-fallback" style="width:${size || 32}px;height:${size || 32}px">${esc((name || '?').slice(0, 1))}</span>`;
  }
  function emptyState(opts) {
    if (CRM.ui && CRM.ui.emptyState) return CRM.ui.emptyState(opts || {});
    return `<div class="cust-empty-inner"><h3>${esc((opts && opts.title) || '暂无数据')}</h3><p class="muted">${esc((opts && opts.description) || '')}</p>${(opts && opts.actionHtml) || ''}</div>`;
  }

  /* ---------------- 负责人选项缓存 ---------------- */
  let ownersCache = null;
  let ownersPromise = null;
  async function loadOwners(force) {
    if (!force && ownersCache) return ownersCache;
    if (!force && ownersPromise) return ownersPromise;
    ownersPromise = CRM.api
      .get('/api/users/options')
      .then((res) => {
        ownersCache = (res && res.users) || [];
        return ownersCache;
      })
      .finally(() => {
        ownersPromise = null;
      });
    return ownersPromise;
  }

  /* ---------------- 错误 / 加载状态 ---------------- */
  function errorState(err, retryAction) {
    const message = (err && err.message) || '网络请求失败，请稍后重试';
    return `<div class="cust-state cust-state-error">
      <div class="cust-state-icon">${ic('alert', 26)}</div>
      <h3>数据加载失败</h3>
      <p class="muted">${esc(message)}</p>
      <button type="button" class="btn btn-secondary btn-sm" data-cust-action="${esc(retryAction || 'reload')}">${ic('refresh', 15)} 重新加载</button>
    </div>`;
  }
  function notifyError(err) {
    if (CRM.ui && CRM.ui.notifyError) CRM.ui.notifyError(err);
    else if (CRM.ui && CRM.ui.toast) CRM.ui.toast((err && err.message) || '操作失败', 'error');
  }
  function toast(msg, type) {
    if (CRM.ui && CRM.ui.toast) CRM.ui.toast(msg, type || 'success');
  }

  /* ---------------- 文件读取 ---------------- */
  function readFileBase64(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => {
        const result = String(reader.result || '');
        const idx = result.indexOf(',');
        resolve(idx >= 0 ? result.slice(idx + 1) : result);
      };
      reader.onerror = () => reject(new Error('文件读取失败，请重新选择文件'));
      reader.readAsDataURL(file);
    });
  }

  /* =====================================================================
   * 新增 / 编辑客户弹窗
   * =================================================================== */
  async function openCustomerForm(opts) {
    const options = opts || {};
    const customer = options.customer || null;
    const isEdit = !!customer;
    const onSaved = options.onSaved || null;

    let owners = [];
    if (isAdmin()) {
      try {
        owners = await loadOwners();
      } catch (err) {
        notifyError(err);
      }
    }

    const srcs = sourceNames();
    if (customer && customer.source && srcs.indexOf(customer.source) < 0) srcs.unshift(customer.source);
    /* 合作状态决定阶段集合：未合作走开发阶段，已合作走经营阶段 */
    const statusValue = (customer && customer.cooperation_status) || '未合作';
    const stages = stagesOf(statusValue);
    const stageValue = (customer && stages.indexOf(customer.stage) >= 0 ? customer.stage : '') || defaultStage(statusValue);
    const ownerValue = customer ? customer.owner_id : (me().id || '');
    const ownerOptionList = owners.map((u) => ({
      value: u.id,
      label: `${u.name || u.username}（${u.role_label || ROLE_LABELS[u.role] || u.role}${u.team_name ? ' · ' + u.team_name : ''}）`
    }));
    if (ownerValue && !ownerOptionList.some((o) => String(o.value) === String(ownerValue))) {
      ownerOptionList.unshift({ value: ownerValue, label: customer ? (customer.owner_name || '当前负责人') : (me().name || '我自己') });
    }

    function chipGroup(name, values, selected) {
      const picked = (selected || []).map(String);
      return `<div class="ff-chip-group">${(values || [])
        .map(
          (v) =>
            `<label class="ff-check${picked.indexOf(String(v)) >= 0 ? ' on' : ''}">
               <input type="checkbox" data-chip="${name}" value="${esc(v)}"${picked.indexOf(String(v)) >= 0 ? ' checked' : ''}>
               <span>${esc(v)}</span>
             </label>`
        )
        .join('')}</div>`;
    }

    const ownerField = isEdit
      ? `<div class="form-field">
           <label class="form-label">负责人</label>
           <div class="input cust-readonly">${esc((customer && customer.owner_name) || '—')}<span class="cust-readonly-hint">变更负责人请使用「转交」</span></div>
         </div>`
      : isAdmin()
        ? `<div class="form-field">
             <label class="form-label">负责人</label>
             <select class="select" name="owner_id">${optionTags(ownerOptionList, ownerValue, null)}</select>
             <div class="form-hint">创建后如需更换负责人，请使用「转交」以保留历史记录。</div>
           </div>`
        : `<div class="form-field">
             <label class="form-label">负责人</label>
             <div class="input cust-readonly">${esc(me().name || '我自己')}<span class="cust-readonly-hint">业务账户默认归属本人</span></div>
           </div>`;

    /* 合作状态 + 阶段 + 健康度：状态切换时整套重渲染，避免出现「已合作 + 待联系」的组合 */
    function statusFieldHtml(status, stage) {
      const list = stagesOf(status);
      const chosen = list.indexOf(stage) >= 0 ? stage : defaultStage(status);
      const isCoop = status === '已合作';
      return `<div class="form-field">
          <label class="form-label" for="cust-status">合作状态 <span class="req">*</span></label>
          <select class="select" id="cust-status" name="cooperation_status">${optionTags(coopList(), status, null)}</select>
          <div class="form-hint">${isCoop ? '已合作客户跟进经营情况' : '未合作客户跟进开发过程'}</div>
        </div>
        <div class="form-field">
          <label class="form-label" for="cust-stage">${isCoop ? '合作阶段' : '开发阶段'}</label>
          <select class="select" id="cust-stage" name="stage">${optionTags(list, chosen, null)}</select>
        </div>
        ${
          isCoop
            ? `<div class="form-field">
                 <label class="form-label" for="cust-health">合作健康度</label>
                 <select class="select" id="cust-health" name="coop_health">${optionTags(healthList(), (customer && customer.coop_health) || '正常', null)}</select>
                 <div class="form-hint">预警 / 流失风险会进入风控名单</div>
               </div>`
            : ''
        }`;
    }

    /* 画像数据在切换性质时暂存，切回来能还原 */
    let profileData = (customer && customer.profile) || {};
    function profileSectionHtml(type) {
      if (!profile().formSection) return '';
      return profile().formSection(type, profileData);
    }

    const body = `<form id="cust-form" class="cust-form" novalidate autocomplete="off">
      <div class="form-grid">
        <div class="form-field">
          <label class="form-label" for="cust-company-name">公司名称 <span class="req">*</span></label>
          <input class="input" id="cust-company-name" name="company_name" maxlength="200" placeholder="例如 Pacific Bridge Logistics" value="${esc((customer && customer.company_name) || '')}">
          <div class="form-error" data-error-for="company_name"></div>
        </div>
        <div class="form-field">
          <label class="form-label" for="cust-type">客户性质 <span class="req">*</span></label>
          <select class="select" id="cust-type" name="customer_type">
            ${optionTags(typeList(), (customer && customer.customer_type) || '直客', null)}
          </select>
          <div class="form-hint" id="cust-type-hint">${esc(profile().typeHint((customer && customer.customer_type) || '直客'))}</div>
          <div class="form-error" data-error-for="customer_type"></div>
        </div>
        <div class="form-field">
          <label class="form-label" for="cust-contact">联系人</label>
          <input class="input" id="cust-contact" name="contact_name" maxlength="80" value="${esc((customer && customer.contact_name) || '')}">
        </div>
        <div class="form-field">
          <label class="form-label" for="cust-position">职位</label>
          <input class="input" id="cust-position" name="position" maxlength="80" value="${esc((customer && customer.position) || '')}">
        </div>
        <div class="form-field">
          <label class="form-label" for="cust-phone">联系电话</label>
          <input class="input" id="cust-phone" name="phone" maxlength="50" value="${esc((customer && customer.phone) || '')}">
        </div>
        <div class="form-field">
          <label class="form-label" for="cust-wechat">微信 / 其他社交联系方式</label>
          <input class="input" id="cust-wechat" name="wechat" maxlength="100" value="${esc((customer && customer.wechat) || '')}">
        </div>
        <div class="form-field">
          <label class="form-label" for="cust-email">邮箱</label>
          <input class="input" id="cust-email" name="email" maxlength="120" placeholder="name@example.com" value="${esc((customer && customer.email) || '')}">
          <div class="form-error" data-error-for="email"></div>
        </div>
        <div class="form-field">
          <label class="form-label" for="cust-website">公司官网</label>
          <input class="input" id="cust-website" name="website" maxlength="200" placeholder="https://" value="${esc((customer && customer.website) || '')}">
        </div>
        <div class="form-field">
          <label class="form-label" for="cust-city">公司所在城市</label>
          <input class="input" id="cust-city" name="city" maxlength="80" value="${esc((customer && customer.city) || '')}">
        </div>
        <div class="form-field">
          <label class="form-label" for="cust-source">客户来源</label>
          <select class="select" id="cust-source" name="source">${optionTags(srcs, (customer && customer.source) || '', '请选择来源')}</select>
        </div>
        <div class="form-field">
          <label class="form-label" for="cust-level">客户等级</label>
          <select class="select" id="cust-level" name="level">${optionTags(levelList(), (customer && customer.level) || '普通', null)}</select>
        </div>
        <div id="cust-status-wrap" class="form-contents">${statusFieldHtml(statusValue, stageValue)}</div>
        ${ownerField}
        <div class="form-field">
          <label class="form-label" for="cust-next-follow">下次跟进时间</label>
          <input class="input" type="datetime-local" id="cust-next-follow" name="next_follow_at" value="${esc(toInputDT(customer && customer.next_follow_at))}">
        </div>
        <div id="cust-profile-wrap" class="form-contents">${profileSectionHtml((customer && customer.customer_type) || '直客')}</div>
        <div class="ff-form-section-title full">商务与结算 <span class="ff-section-hint">货量、毛利与结算条件用于评估客户价值与授信</span></div>
        <div class="form-field">
          <label class="form-label" for="cust-volume">月均货量</label>
          <input class="input" id="cust-volume" name="monthly_volume" type="number" min="0" step="0.01" placeholder="0" value="${esc((customer && customer.monthly_volume) || '')}">
          <div class="form-error" data-error-for="monthly_volume"></div>
        </div>
        <div class="form-field">
          <label class="form-label" for="cust-unit">货量单位</label>
          <select class="select" id="cust-unit" name="volume_unit">${optionTags((meta().volume_units) || ['TEU', '柜', '票', 'CBM', 'KG'], (customer && customer.volume_unit) || 'TEU', null)}</select>
        </div>
        <div class="form-field">
          <label class="form-label" for="cust-gp">月均毛利</label>
          <input class="input" id="cust-gp" name="monthly_gp" type="number" min="0" step="0.01" placeholder="0" value="${esc((customer && customer.monthly_gp) || '')}">
          <div class="form-error" data-error-for="monthly_gp"></div>
        </div>
        <div class="form-field">
          <label class="form-label" for="cust-currency">结算币种</label>
          <select class="select" id="cust-currency" name="currency">${optionTags((meta().currencies) || ['USD', 'RMB'], (customer && customer.currency) || 'USD', null)}</select>
        </div>
        <div class="form-field">
          <label class="form-label" for="cust-incoterms">贸易条款</label>
          <select class="select" id="cust-incoterms" name="incoterms">${optionTags((meta().incoterms) || ['FOB', 'EXW', 'CIF', 'DDP', 'DDU', 'FCA', 'CFR'], (customer && customer.incoterms) || '', '请选择条款')}</select>
        </div>
        <div class="form-field">
          <label class="form-label" for="cust-payment">付款方式</label>
          <select class="select" id="cust-payment" name="payment_term">${optionTags((meta().payment_terms) || ['预付', '到付', '票结', '周结', '月结'], (customer && customer.payment_term) || '', '请选择付款方式')}</select>
        </div>
        <div class="form-field">
          <label class="form-label" for="cust-credit">账期（天）</label>
          <input class="input" id="cust-credit" name="credit_days" type="number" min="0" max="365" step="1" placeholder="0" value="${esc((customer && customer.credit_days) || '')}">
          <div class="form-hint">月结客户填写 30 / 45 / 60，现结留空即可。</div>
          <div class="form-error" data-error-for="credit_days"></div>
        </div>
        <div class="form-field full">
          <label class="form-label">合作船司</label>
          ${chipGroup('carriers', carrierList(), (customer && customer.carriers) || [])}
        </div>
        <div class="form-field full">
          <label class="form-label">增值服务</label>
          ${chipGroup('value_services', valueServiceList(), (customer && customer.value_services) || [])}
        </div>
        <div class="form-field full">
          <label class="form-label" for="cust-remark">备注</label>
          <textarea class="textarea" id="cust-remark" name="remark" rows="3" maxlength="5000" placeholder="客户背景、合作偏好、注意事项等">${esc((customer && customer.remark) || '')}</textarea>
        </div>
        <div class="form-error cust-form-global" id="cust-form-global" hidden></div>
      </div>
    </form>`;

    let modal = null;
    modal = CRM.ui.modal({
      title: isEdit ? '编辑客户' : '新增客户',
      subtitle: isEdit
        ? `${customer.company_name} · ${customer.code || ''}`
        : '带 * 为必填项，客户编号由系统自动生成',
      size: 'lg',
      body: body,
      footer: `<button type="button" class="btn btn-secondary" id="cust-form-cancel">取消</button>
               <button type="button" class="btn btn-primary" id="cust-form-save">${isEdit ? '保存修改' : '创建客户'}</button>`,
      onMount(root) {
        defer(() => bindForm(root));
      }
    });

    function bindForm(root) {
      const form = pick(root, 'cust-form');
      const saveBtn = pick(root, 'cust-form-save');
      const cancelBtn = pick(root, 'cust-form-cancel');
      const globalError = pick(root, 'cust-form-global');
      if (!form || !saveBtn) return;

      if (cancelBtn) cancelBtn.onclick = () => modal.close();
      form.querySelectorAll('.ff-check input[data-chip]').forEach((box) => {
        box.addEventListener('change', () => {
          const label = box.closest('.ff-check');
          if (label) label.classList.toggle('on', box.checked);
        });
      });
      if (profile().bindChips) profile().bindChips(form);

      /* 客户性质切换 → 画像字段组整套替换（先把已填的存起来） */
      const typeSelect = pick(root, 'cust-type');
      const typeHintEl = pick(root, 'cust-type-hint');
      let currentType = (customer && customer.customer_type) || '直客';
      if (typeSelect) {
        typeSelect.addEventListener('change', () => {
          if (profile().read) profileData = Object.assign({}, profileData || {}, profile().read(form, currentType));
          currentType = typeSelect.value;
          if (typeHintEl) typeHintEl.textContent = profile().typeHint ? profile().typeHint(currentType) : '';
          const wrap = pick(root, 'cust-profile-wrap');
          if (wrap) {
            wrap.innerHTML = profileSectionHtml(currentType);
            if (profile().bindChips) profile().bindChips(wrap);
          }
        });
      }

      /* 合作状态切换 → 阶段集合与健康度整套替换 */
      const bindStatus = () => {
        const statusSelect = pick(root, 'cust-status');
        if (!statusSelect) return;
        statusSelect.addEventListener('change', () => {
          const stageEl = pick(root, 'cust-stage');
          const keepStage = stageEl ? stageEl.value : '';
          const wrap = pick(root, 'cust-status-wrap');
          if (!wrap) return;
          wrap.innerHTML = statusFieldHtml(statusSelect.value, keepStage);
          bindStatus();
        });
      };
      bindStatus();

      saveBtn.onclick = () => form.requestSubmit();
      form.addEventListener('submit', async (ev) => {
        ev.preventDefault();
        if (saveBtn.disabled) return;
        clearErrors();
        const values = {};
        new FormData(form).forEach((v, k) => {
          values[k] = typeof v === 'string' ? v.trim() : v;
        });
        let ok = true;
        if (!values.company_name) {
          setError('company_name', '请填写公司名称');
          ok = false;
        }
        if (typeList().indexOf(values.customer_type) < 0) {
          setError('customer_type', '请选择客户性质');
          ok = false;
        }
        if (values.email && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(values.email)) {
          setError('email', '邮箱格式不正确');
          ok = false;
        }
        if (values.monthly_volume && !(Number(values.monthly_volume) >= 0)) {
          setError('monthly_volume', '月均货量必须是不小于 0 的数字');
          ok = false;
        }
        if (values.monthly_gp && !(Number(values.monthly_gp) >= 0)) {
          setError('monthly_gp', '月均毛利必须是不小于 0 的数字');
          ok = false;
        }
        if (values.credit_days && !(Number(values.credit_days) >= 0 && Number(values.credit_days) <= 365)) {
          setError('credit_days', '账期应为 0-365 天');
          ok = false;
        }
        if (!ok) {
          const first = form.querySelector('.cust-invalid');
          if (first) first.focus();
          return;
        }
        const payload = {
          company_name: values.company_name,
          customer_type: values.customer_type,
          contact_name: values.contact_name || '',
          position: values.position || '',
          phone: values.phone || '',
          wechat: values.wechat || '',
          email: values.email || '',
          website: values.website || '',
          city: values.city || '',
          source: values.source || '',
          level: values.level || '普通',
          cooperation_status: values.cooperation_status || '未合作',
          stage: values.stage || defaultStage(values.cooperation_status || '未合作'),
          coop_health: values.cooperation_status === '已合作' ? (values.coop_health || '正常') : '',
          profile: profile().read ? Object.assign({}, profileData || {}, profile().read(form, values.customer_type)) : {},
          next_follow_at: values.next_follow_at || '',
          remark: values.remark || '',
          carriers: readChips(form, 'carriers'),
          monthly_volume: values.monthly_volume ? Number(values.monthly_volume) : 0,
          volume_unit: values.volume_unit || 'TEU',
          monthly_gp: values.monthly_gp ? Number(values.monthly_gp) : 0,
          currency: values.currency || 'USD',
          incoterms: values.incoterms || '',
          payment_term: values.payment_term || '',
          credit_days: values.credit_days ? Number(values.credit_days) : 0,
          value_services: readChips(form, 'value_services')
        };
        if (!isEdit && isAdmin() && values.owner_id) payload.owner_id = Number(values.owner_id);

        saveBtn.disabled = true;
        const originalText = saveBtn.textContent;
        saveBtn.textContent = isEdit ? '保存中…' : '创建中…';
        try {
          const res = isEdit
            ? await CRM.api.put('/api/customers/' + customer.id, payload)
            : await CRM.api.post('/api/customers', payload);
          toast((res && res.message) || (isEdit ? '客户信息已保存' : '客户创建成功'));
          modal.close();
          if (onSaved) onSaved(res || {});
        } catch (err) {
          if (globalError) {
            globalError.hidden = false;
            globalError.textContent = (err && err.message) || '保存失败，请稍后重试';
          }
          notifyError(err);
          saveBtn.disabled = false;
          saveBtn.textContent = originalText;
        }
      });

      function clearErrors() {
        form.querySelectorAll('.form-error[data-error-for]').forEach((el) => {
          el.textContent = '';
        });
        form.querySelectorAll('.cust-invalid').forEach((el) => el.classList.remove('cust-invalid'));
        if (globalError) {
          globalError.hidden = true;
          globalError.textContent = '';
        }
      }
      function setError(name, msg) {
        const errEl = form.querySelector(`[data-error-for="${name}"]`);
        if (errEl) errEl.textContent = msg;
        const input = form.querySelector(`[name="${name}"]`);
        if (input) input.classList.add('cust-invalid');
      }
      function readChips(scope, name) {
        return Array.from(scope.querySelectorAll(`input[data-chip="${name}"]:checked`)).map((el) => el.value);
      }
    }
  }

  /* =====================================================================
   * 转交客户
   * =================================================================== */
  async function openTransferModal(customer, onDone) {
    let owners = [];
    try {
      owners = await loadOwners(true);
    } catch (err) {
      notifyError(err);
      return;
    }
    const candidates = owners.filter((u) => String(u.id) !== String(customer.owner_id));
    if (!candidates.length) {
      toast('当前没有可转交的其他负责人', 'warning');
      return;
    }
    const options = candidates.map((u) => ({
      value: u.id,
      label: `${u.name || u.username}（${u.role_label || ROLE_LABELS[u.role] || u.role}${u.team_name ? ' · ' + u.team_name : ''}）`
    }));
    const body = `<form id="cust-transfer-form" class="cust-form" novalidate>
      <div class="cust-transfer-summary">
        <div class="cust-transfer-row"><span class="muted">客户</span><strong>${esc(customer.company_name)}</strong><span class="cust-code">${esc(customer.code || '')}</span></div>
        <div class="cust-transfer-row"><span class="muted">当前负责人</span><span>${esc(customer.owner_name || '—')}${customer.team_name ? ' · ' + esc(customer.team_name) : ''}</span></div>
      </div>
      <div class="form-field">
        <label class="form-label" for="cust-transfer-owner">转交给 <span class="req">*</span></label>
        <select class="select" id="cust-transfer-owner" name="to_owner_id">${optionTags(options, options[0] && options[0].value, null)}</select>
        <div class="form-error" data-error-for="to_owner_id"></div>
      </div>
      <div class="form-field">
        <label class="form-label" for="cust-transfer-reason">转交原因</label>
        <textarea class="textarea" id="cust-transfer-reason" name="reason" rows="3" maxlength="500" placeholder="例如：客户业务调整、离职交接、区域重新划分…"></textarea>
      </div>
      <div class="cust-note cust-note-info">
        ${ic('check', 16)}
        <span>转交后客户负责人与所属团队将更新，<strong>原始开发人、全部历史跟进、阶段变更、任务与转交记录都会完整保留</strong>，不会丢失。</span>
      </div>
    </form>`;

    let modal = null;
    modal = CRM.ui.modal({
      title: '转交客户',
      subtitle: '转交记录将写入客户详情，可追溯前后负责人',
      size: 'md',
      body: body,
      footer: `<button type="button" class="btn btn-secondary" id="cust-transfer-cancel">取消</button>
               <button type="button" class="btn btn-primary" id="cust-transfer-submit">${ic('transfer', 15)} 确认转交</button>`,
      onMount(root) {
        defer(() => {
          const form = pick(root, 'cust-transfer-form');
          const submitBtn = pick(root, 'cust-transfer-submit');
          const cancelBtn = pick(root, 'cust-transfer-cancel');
          if (cancelBtn) cancelBtn.onclick = () => modal.close();
      form.querySelectorAll('.ff-check input[data-chip]').forEach((box) => {
        box.addEventListener('change', () => {
          const label = box.closest('.ff-check');
          if (label) label.classList.toggle('on', box.checked);
        });
      });
          if (!form || !submitBtn) return;
          submitBtn.onclick = async () => {
            const values = {};
            new FormData(form).forEach((v, k) => {
              values[k] = typeof v === 'string' ? v.trim() : v;
            });
            const errEl = form.querySelector('[data-error-for="to_owner_id"]');
            if (!values.to_owner_id) {
              if (errEl) errEl.textContent = '请选择转交后的负责人';
              return;
            }
            const target = candidates.find((u) => String(u.id) === String(values.to_owner_id));
            const confirmed = await CRM.ui.confirm({
              title: '确认转交客户',
              message: `确认将「${customer.company_name}」转交给「${target ? target.name : '所选负责人'}」？转交后历史记录与原始开发人信息将完整保留。`,
              confirmText: '确认转交'
            });
            if (!confirmed) return;
            submitBtn.disabled = true;
            submitBtn.textContent = '转交中…';
            try {
              const res = await CRM.api.post('/api/customers/' + customer.id + '/transfer', {
                to_owner_id: Number(values.to_owner_id),
                reason: values.reason || ''
              });
              toast((res && res.message) || '客户已转交');
              modal.close();
              if (onDone) onDone(res || {});
            } catch (err) {
              notifyError(err);
              submitBtn.disabled = false;
              submitBtn.innerHTML = ic('transfer', 15) + ' 确认转交';
            }
          };
        });
      }
    });
  }

  /* =====================================================================
   * 删除客户（软删除）
   * =================================================================== */
  async function deleteCustomer(customer, onDone) {
    const confirmed = await CRM.ui.confirm({
      title: '删除客户',
      message: `确认将「${customer.company_name}」移入回收站？删除后客户及其关联任务将从列表与工作台隐藏，管理员可在「回收站」中恢复。`,
      confirmText: '移入回收站',
      danger: true
    });
    if (!confirmed) return;
    try {
      const res = await CRM.api.del('/api/customers/' + customer.id);
      toast((res && res.message) || '客户已移入回收站，可由管理员恢复');
      if (onDone) onDone(res || {});
    } catch (err) {
      notifyError(err);
    }
  }

  /* =====================================================================
   * 回收站（管理员）
   * =================================================================== */
  function openRecycleBin(onChanged) {
    const state = { search: '', page: 1, page_size: 10, total: 0, loading: false };
    const body = `<div class="cust-recycle">
      <div class="cust-recycle-toolbar">
        <div class="search-box cust-search">
          ${ic('search', 16)}
          <input class="cust-search-input" id="cust-recycle-search" type="search" placeholder="搜索公司名称 / 联系人 / 电话" autocomplete="off">
        </div>
        <button type="button" class="btn btn-secondary btn-sm" id="cust-recycle-search-btn">搜索</button>
      </div>
      <div class="cust-note cust-note-info">
        ${ic('restore', 16)}
        <span>删除的客户会保留全部历史数据。恢复后客户及其任务将重新出现在客户列表中。</span>
      </div>
      <div id="cust-recycle-list" class="cust-recycle-list"></div>
    </div>`;
    let modal = null;
    modal = CRM.ui.modal({
      title: '客户回收站',
      subtitle: '仅管理员可见 · 支持搜索与恢复软删除客户',
      size: 'xl',
      body: body,
      footer: `<button type="button" class="btn btn-secondary" id="cust-recycle-close">关闭</button>`,
      onMount(root) {
        defer(() => {
          const closeBtn = pick(root, 'cust-recycle-close');
          if (closeBtn) closeBtn.onclick = () => modal.close();
          const searchInput = pick(root, 'cust-recycle-search');
          const searchBtn = pick(root, 'cust-recycle-search-btn');
          const listEl = pick(root, 'cust-recycle-list');
          if (searchBtn) {
            searchBtn.onclick = () => {
              state.search = (searchInput && searchInput.value.trim()) || '';
              state.page = 1;
              load();
            };
          }
          if (searchInput) {
            searchInput.addEventListener('keydown', (ev) => {
              if (ev.key === 'Enter') {
                ev.preventDefault();
                state.search = searchInput.value.trim();
                state.page = 1;
                load();
              }
            });
          }
          if (listEl) {
            listEl.addEventListener('click', async (ev) => {
              const btn = ev.target.closest('[data-cust-recycle-action]');
              if (!btn) return;
              if (btn.dataset.custRecycleAction === 'reload') {
                load();
                return;
              }
              if (btn.dataset.custRecycleAction === 'restore') {
                const id = Number(btn.dataset.id);
                const name = btn.dataset.name || '';
                const confirmed = await CRM.ui.confirm({
                  title: '恢复客户',
                  message: `确认恢复客户「${name}」？恢复后该客户及其任务将重新出现在客户列表。`,
                  confirmText: '恢复客户'
                });
                if (!confirmed) return;
                btn.disabled = true;
                try {
                  const res = await CRM.api.post('/api/customers/' + id + '/restore', {});
                  toast((res && res.message) || '客户已恢复');
                  if (onChanged) onChanged();
                  load();
                } catch (err) {
                  notifyError(err);
                  btn.disabled = false;
                }
              }
            });
          }
          load();

          async function load() {
            if (!listEl) return;
            state.loading = true;
            listEl.innerHTML = `<div class="cust-skel-lines">${'<span class="cust-skel"></span>'.repeat(5)}</div>`;
            try {
              const res = await CRM.api.get('/api/customers/deleted', {
                search: state.search,
                page: state.page,
                page_size: state.page_size
              });
              const rows = (res && res.customers) || [];
              const pagination = (res && res.pagination) || { page: 1, page_size: state.page_size, total: rows.length, pages: 1 };
              state.total = pagination.total || 0;
              if (!rows.length) {
                listEl.innerHTML = `<div class="cust-empty-inner"><p class="muted">${state.search ? '没有匹配的已删除客户' : '回收站为空，没有已删除的客户'}</p></div>`;
                return;
              }
              listEl.innerHTML = `<div class="table-wrap">
                <table class="data-table cust-table cust-recycle-table">
                  <thead><tr><th>客户编号</th><th>公司名称</th><th>类型</th><th>负责人</th><th>删除时间</th><th>删除人</th><th>操作</th></tr></thead>
                  <tbody>${rows
                    .map(
                      (c) => `<tr>
                        <td><span class="cust-code">${esc(c.code)}</span></td>
                        <td><span class="cust-company-text">${esc(c.company_name)}</span></td>
                        <td>${typeBadge(c.customer_type)}</td>
                        <td>${esc(c.owner_name || '—')}${c.team_name ? `<div class="cust-sub">${esc(c.team_name)}</div>` : ''}</td>
                        <td>${dateTimeText(c.deleted_at)}</td>
                        <td>${esc(c.deleter_name || '—')}</td>
                        <td><button type="button" class="btn btn-secondary btn-sm" data-cust-recycle-action="restore" data-id="${c.id}" data-name="${esc(c.company_name)}">${ic('restore', 14)} 恢复</button></td>
                      </tr>`
                    )
                    .join('')}</tbody>
                </table>
              </div>
              <div class="table-footer cust-table-footer">
                <span class="muted text-sm">共 ${fmtNum(state.total)} 个已删除客户</span>
                <div class="cust-pagination">${CRM.ui.paginationHTML(pagination)}</div>
              </div>`;
              const pgEl = listEl.querySelector('.cust-pagination');
              if (pgEl && CRM.ui.bindPagination) {
                CRM.ui.bindPagination(pgEl, (p) => {
                  state.page = p;
                  load();
                });
              }
            } catch (err) {
              listEl.innerHTML = `<div class="cust-state cust-state-error">
                <div class="cust-state-icon">${ic('alert', 24)}</div>
                <h3>回收站加载失败</h3>
                <p class="muted">${esc((err && err.message) || '请稍后重试')}</p>
                <button type="button" class="btn btn-secondary btn-sm" data-cust-recycle-action="reload">${ic('refresh', 14)} 重新加载</button>
              </div>`;
              notifyError(err);
            } finally {
              state.loading = false;
            }
          }
        });
      }
    });
  }

  /* =====================================================================
   * Excel 导入向导（3 步）
   * =================================================================== */
  function openImportWizard(onImported) {
    const MAX_SIZE = 12 * 1024 * 1024;
    const state = {
      step: 1,
      file: null,
      preview: null,
      dupAction: '',
      rowFilter: 'all',
      busy: false,
      result: null
    };
    const body = `<div class="cust-wizard">
      <div class="cust-steps" id="cust-steps"></div>
      <div id="cust-import-body" class="cust-import-body"></div>
    </div>`;
    let modal = null;
    modal = CRM.ui.modal({
      title: 'Excel 导入客户',
      subtitle: '三步完成：下载模板 → 上传预览 → 确认导入',
      size: 'xl',
      closeOnBackdrop: false,
      body: body,
      footer: null,
      onMount(root) {
        defer(() => {
          const shell = pick(root, 'cust-import-body');
          if (!shell) return;
          shell.addEventListener('click', async (ev) => {
            const btn = ev.target.closest('[data-wiz-action]');
            if (!btn) return;
            const action = btn.dataset.wizAction;
            if (action === 'template') return downloadTemplate();
            if (action === 'cancel') return modal.close();
            if (action === 'next') return startPreview();
            if (action === 'back') {
              state.step = 1;
              state.preview = null;
              state.dupAction = '';
              renderAll();
              return;
            }
            if (action === 'confirm') return confirmImport();
            if (action === 'finish') {
              modal.close();
              return;
            }
            if (action === 'again') {
              state.step = 1;
              state.file = null;
              state.preview = null;
              state.dupAction = '';
              state.result = null;
              state.rowFilter = 'all';
              renderAll();
              return;
            }
            if (action === 'row-filter') {
              state.rowFilter = btn.dataset.filter || 'all';
              renderStep2();
              return;
            }
            if (action === 'rechoose') {
              state.step = 1;
              state.preview = null;
              state.dupAction = '';
              renderAll();
              return;
            }
          });
          shell.addEventListener('change', (ev) => {
            const target = ev.target;
            if (target && target.id === 'cust-import-file') {
              handleFile(target.files && target.files[0]);
              return;
            }
            if (target && target.name === 'dup-action') {
              state.dupAction = target.value;
              refreshConfirmState();
            }
          });
          renderAll();
        });

        function downloadTemplate() {
          try {
            const p = CRM.api.download('/api/customers/import/template', '国际物流CRM客户导入模板.xlsx');
            if (p && p.catch) p.catch((err) => notifyError(err));
            toast('正在下载导入模板');
          } catch (err) {
            notifyError(err);
          }
        }

        function handleFile(file) {
          if (!file) return;
          const name = String(file.name || '');
          if (!/\.(xlsx|xlsm)$/i.test(name)) {
            toast('仅支持 .xlsx / .xlsm 格式，请使用系统标准模板', 'error');
            return;
          }
          if (file.size > MAX_SIZE) {
            toast('Excel 文件不能超过 12MB', 'error');
            return;
          }
          state.file = file;
          renderStep1();
        }

        async function startPreview() {
          if (!state.file || state.busy) return;
          state.busy = true;
          state.step = 2;
          state.preview = null;
          state.dupAction = '';
          state.rowFilter = 'all';
          renderAll();
          try {
            const content = await readFileBase64(state.file);
            const res = await CRM.api.post('/api/customers/import/preview', {
              filename: state.file.name,
              content_base64: content
            });
            state.preview = res || {};
            state.busy = false;
            if (!state.preview.draft_id) throw new Error('预览结果缺少 draft_id，请重新上传');
            renderStep2();
          } catch (err) {
            state.busy = false;
            state.step = 1;
            renderAll();
            notifyError(err);
          }
        }

        async function confirmImport() {
          if (!state.preview || state.busy) return;
          if (state.preview.counts && state.preview.counts.duplicate > 0 && !state.dupAction) return;
          state.busy = true;
          refreshConfirmState();
          try {
            const res = await CRM.api.post('/api/customers/import/confirm', {
              draft_id: state.preview.draft_id,
              duplicate_action: state.dupAction || 'skip'
            });
            state.result = res || {};
            state.busy = false;
            state.step = 3;
            renderAll();
            toast((res && res.message) || '导入完成');
            if (onImported) onImported();
          } catch (err) {
            state.busy = false;
            refreshConfirmState();
            notifyError(err);
          }
        }

        /* ---------- 渲染 ---------- */
        function renderAll() {
          renderSteps();
          if (state.step === 1) renderStep1();
          else if (state.step === 2) renderStep2();
          else renderStep3();
        }

        function renderSteps() {
          const host = $('cust-steps');
          if (!host) return;
          const labels = ['选择文件', '预览确认', '导入结果'];
          host.innerHTML = labels
            .map((label, i) => {
              const n = i + 1;
              const cls = state.step === n ? 'active' : state.step > n ? 'done' : '';
              const mark = state.step > n ? ic('check', 14) : String(n);
              return `<div class="cust-step ${cls}"><span class="cust-step-no">${mark}</span><span class="cust-step-label">${label}</span></div>`;
            })
            .join('<span class="cust-step-line"></span>');
        }

        function renderStep1() {
          const host = $('cust-import-body');
          if (!host) return;
          const file = state.file;
          host.innerHTML = `<div class="cust-import-step">
            <div class="cust-template-box">
              <div class="cust-template-info">
                <div class="cust-template-icon">${ic('xlsx', 26)}</div>
                <div>
                  <h4>第 1 步：下载并填写标准模板</h4>
                  <p class="muted text-sm">请保留「公司名称*」「客户性质*」列，客户性质可选直客 / 同行 / 海外代理 / 报关行 / 拖车行 / 仓储，并支持航线、箱型、船司、月货量等货代字段。单次最多导入 1000 行，文件不超过 12MB。</p>
                </div>
              </div>
              <button type="button" class="btn btn-secondary" data-wiz-action="template">${ic('download', 15)} 下载模板</button>
            </div>
            <label class="cust-dropzone" for="cust-import-file">
              <span class="cust-dropzone-icon">${ic('upload', 28)}</span>
              <strong>点击选择 Excel 文件</strong>
              <span class="text-sm muted">支持 .xlsx / .xlsm，最大 12MB</span>
              <input type="file" id="cust-import-file" accept=".xlsx,.xlsm" hidden>
            </label>
            ${
              file
                ? `<div class="cust-file-meta">
                    <span class="cust-file-icon">${ic('xlsx', 22)}</span>
                    <div class="cust-file-info">
                      <strong>${esc(file.name)}</strong>
                      <span class="text-sm muted">${fileSize(file.size)}</span>
                    </div>
                    <button type="button" class="btn btn-ghost btn-sm" data-wiz-action="rechoose">重新选择</button>
                  </div>`
                : `<p class="cust-upload-hint muted text-sm">尚未选择文件。请使用下载的标准模板填写后上传，系统会在下一步进行逐行校验与重复检查。</p>`
            }
            <div class="cust-wizard-actions">
              <button type="button" class="btn btn-secondary" data-wiz-action="cancel">取消</button>
              <button type="button" class="btn btn-primary" data-wiz-action="next" ${file ? '' : 'disabled'}>开始预览 ${ic('arrowRight', 15)}</button>
            </div>
          </div>`;
        }

        function renderStep2() {
          const host = $('cust-import-body');
          if (!host) return;
          if (state.busy) {
            host.innerHTML = `<div class="cust-import-loading">
              <div class="cust-spinner"></div>
              <h4>正在校验 Excel 文件…</h4>
              <p class="muted text-sm">正在逐行检查必填字段、格式、负责人与疑似重复客户，请稍候。</p>
            </div>`;
            return;
          }
          const preview = state.preview || {};
          const counts = preview.counts || { total: 0, ok: 0, duplicate: 0, error: 0 };
          const rows = preview.rows || [];
          const filtered = rows.filter((r) => state.rowFilter === 'all' || r.status === state.rowFilter);
          const statusMeta = {
            ok: { label: '可导入', cls: 'badge-green' },
            duplicate: { label: '疑似重复', cls: 'badge-amber' },
            error: { label: '错误', cls: 'badge-red' }
          };
          const dupBlock = counts.duplicate > 0
            ? `<div class="cust-dup-block">
                <div class="cust-dup-head">${ic('alert', 18)} 检测到 <strong>${fmtNum(counts.duplicate)}</strong> 行疑似重复客户，请明确选择处理方式（系统不会静默处理）：</div>
                <label class="cust-radio"><input type="radio" name="dup-action" value="skip" ${state.dupAction === 'skip' ? 'checked' : ''}><span><strong>跳过重复</strong>：保留系统中已有客户，仅导入其余行（推荐）</span></label>
                <label class="cust-radio"><input type="radio" name="dup-action" value="import" ${state.dupAction === 'import' ? 'checked' : ''}><span><strong>仍然导入</strong>：重复行也会创建为新客户，可能出现同名/同电话客户</span></label>
              </div>`
            : '';
          host.innerHTML = `<div class="cust-import-step">
            <div class="cust-preview-head">
              <div>
                <h4>第 2 步：预览确认</h4>
                <p class="muted text-sm">文件：${esc(preview.filename || (state.file && state.file.name) || '')} · 系统已校验全部数据行</p>
              </div>
              <button type="button" class="btn btn-ghost btn-sm" data-wiz-action="back">${ic('back', 14)} 上一步</button>
            </div>
            <div class="cust-preview-stats">
              <div class="cust-preview-stat"><span class="stat-label">总行数</span><strong>${fmtNum(counts.total)}</strong></div>
              <div class="cust-preview-stat cust-tone-green"><span class="stat-label">可导入</span><strong>${fmtNum(counts.ok)}</strong></div>
              <div class="cust-preview-stat cust-tone-amber"><span class="stat-label">疑似重复</span><strong>${fmtNum(counts.duplicate)}</strong></div>
              <div class="cust-preview-stat cust-tone-red"><span class="stat-label">数据错误</span><strong>${fmtNum(counts.error)}</strong></div>
            </div>
            ${dupBlock}
            <div class="cust-row-filter">
              ${[
                ['all', '全部', counts.total],
                ['ok', '可导入', counts.ok],
                ['duplicate', '疑似重复', counts.duplicate],
                ['error', '错误', counts.error]
              ]
                .map(
                  ([key, label, count]) =>
                    `<button type="button" class="chip ${state.rowFilter === key ? 'active' : ''}" data-wiz-action="row-filter" data-filter="${key}">${label} <span class="cust-chip-count">${fmtNum(count)}</span></button>`
                )
                .join('')}
            </div>
            <div class="cust-preview-table table-wrap">
              ${
                filtered.length
                  ? `<table class="data-table cust-table">
                      <thead><tr><th>行号</th><th>公司名称</th><th>类型</th><th>联系人</th><th>电话</th><th>负责人</th><th>阶段</th><th>状态</th><th>原因 / 说明</th></tr></thead>
                      <tbody>${filtered
                        .map((r) => {
                          const sm = statusMeta[r.status] || { label: r.status, cls: 'badge-gray' };
                          const reasons = (r.reasons || []).join('；');
                          return `<tr class="cust-preview-row cust-row-${esc(r.status)}">
                            <td class="cust-row-no">${esc(r.row_number)}</td>
                            <td class="cust-cell-company">${r.company_name ? esc(r.company_name) : DASH}</td>
                            <td>${typeBadge(r.customer_type)}</td>
                            <td>${val(r.contact_name)}</td>
                            <td>${val(r.phone)}</td>
                            <td>${val(r.owner_name)}</td>
                            <td>${val(r.stage)}</td>
                            <td><span class="badge ${sm.cls}">${esc(sm.label)}</span></td>
                            <td class="cust-row-reason">${reasons ? esc(reasons) : '<span class="muted">—</span>'}</td>
                          </tr>`;
                        })
                        .join('')}</tbody>
                    </table>`
                  : `<div class="cust-empty-inner"><p class="muted">当前筛选条件下没有数据行</p></div>`
              }
            </div>
            <div class="cust-wizard-actions">
              <button type="button" class="btn btn-secondary" data-wiz-action="back">${ic('back', 14)} 上一步</button>
              <button type="button" class="btn btn-primary" data-wiz-action="confirm" id="cust-import-confirm" ${importableCount() > 0 && (counts.duplicate === 0 || state.dupAction) ? '' : 'disabled'}>
                ${ic('check', 15)} 确认导入
              </button>
            </div>
            <p class="cust-wizard-tip muted text-sm" id="cust-import-tip">${importTip(counts)}</p>
          </div>`;
        }

        function importableCount() {
          const counts = (state.preview && state.preview.counts) || {};
          return (counts.ok || 0) + (state.dupAction === 'import' ? counts.duplicate || 0 : 0);
        }
        function importTip(counts) {
          if (counts.total === 0) return '文件中没有可导入的数据行。';
          if (counts.duplicate > 0 && !state.dupAction) return '请先选择疑似重复数据的处理方式，确认导入按钮才会启用。';
          const n = importableCount();
          if (n <= 0) return '当前选择下没有可导入的数据行。';
          return `将导入 ${n} 行${state.dupAction === 'skip' && counts.duplicate ? `，跳过 ${counts.duplicate} 行疑似重复数据` : ''}${counts.error ? `，${counts.error} 行数据错误将被跳过` : ''}。`;
        }
        function refreshConfirmState() {
          const confirmBtn = $('cust-import-confirm');
          const tip = $('cust-import-tip');
          const counts = (state.preview && state.preview.counts) || {};
          if (confirmBtn) confirmBtn.disabled = state.busy || importableCount() <= 0 || (counts.duplicate > 0 && !state.dupAction);
          if (tip) tip.textContent = importTip(counts);
        }

        function renderStep3() {
          const host = $('cust-import-body');
          if (!host) return;
          const res = state.result || {};
          const errors = res.errors || [];
          const total = (res.success || 0) + (res.skipped || 0) + (res.failed || 0);
          host.innerHTML = `<div class="cust-import-step">
            <div class="cust-result-head">
              <div class="cust-result-icon">${ic('check', 28)}</div>
              <div>
                <h4>第 3 步：导入完成</h4>
                <p class="muted text-sm">${esc(res.message || '导入结果如下')}</p>
              </div>
            </div>
            <div class="cust-preview-stats cust-result-stats">
              <div class="cust-preview-stat"><span class="stat-label">处理总行数</span><strong>${fmtNum(total)}</strong></div>
              <div class="cust-preview-stat cust-tone-green"><span class="stat-label">成功导入</span><strong>${fmtNum(res.success || 0)}</strong></div>
              <div class="cust-preview-stat cust-tone-amber"><span class="stat-label">跳过重复</span><strong>${fmtNum(res.skipped || 0)}</strong></div>
              <div class="cust-preview-stat cust-tone-red"><span class="stat-label">失败</span><strong>${fmtNum(res.failed || 0)}</strong></div>
            </div>
            ${
              errors.length
                ? `<div class="cust-result-errors">
                    <h5>错误明细（最多显示 100 条）</h5>
                    <div class="cust-preview-table table-wrap">
                      <table class="data-table cust-table">
                        <thead><tr><th>行号</th><th>公司名称</th><th>失败原因</th></tr></thead>
                        <tbody>${errors
                          .map(
                            (e) => `<tr><td class="cust-row-no">${esc(e.row_number)}</td><td>${val(e.company_name)}</td><td class="cust-row-reason">${esc((e.reasons || []).join('；'))}</td></tr>`
                          )
                          .join('')}</tbody>
                      </table>
                    </div>
                  </div>`
                : `<div class="cust-note cust-note-success">${ic('check', 16)}<span>全部数据处理完成，没有失败明细。</span></div>`
            }
            <div class="cust-wizard-actions">
              <button type="button" class="btn btn-secondary" data-wiz-action="again">${ic('upload', 15)} 再导入一个文件</button>
              <button type="button" class="btn btn-primary" data-wiz-action="finish">完成</button>
            </div>
          </div>`;
        }
      }
    });
  }

  /* =====================================================================
   * 客户列表页 #/customers
   * =================================================================== */
  function renderList(container, route) {
    container.innerHTML = '';
    const page = document.createElement('div');
    page.className = 'page cust-page';
    container.appendChild(page);

    const query = (route && route.query) || {};
    const initialPageSize = [20, 50, 100].indexOf(Number(query.page_size)) >= 0 ? Number(query.page_size) : 20;
    const state = {
      filters: {
        search: query.search || '',
        customer_type: query.customer_type || '',
        cooperation_status: query.cooperation_status || '',
        coop_health: query.coop_health || '',
        owner_id: query.owner_id || '',
        team_id: query.team_id || '',
        level: query.level || '',
        source: query.source || '',
        stage: query.stage || '',
        follow: query.follow || ''
      },
      sort: ['last_follow_at', 'monthly_volume', 'monthly_gp', 'next_follow_at'].indexOf(query.sort) >= 0 ? query.sort : 'created_at',
      order: query.order === 'asc' ? 'asc' : 'desc',
      page: Math.max(1, parseInt(query.page, 10) || 1),
      page_size: initialPageSize
    };
    let lastData = null;
    let loadSeq = 0;

    paint();
    page.addEventListener('click', onClick);
    page.addEventListener('change', onChange);
    page.addEventListener('keydown', onKeydown);

    if (String(query['new']) === '1') {
      stripNewQuery();
      openCustomerForm({ onSaved: () => load() });
    }
    load();

    /* ---------------- 页面骨架 ---------------- */
    function paint() {
      page.innerHTML =
        `<div class="page-header cust-page-header">
          <div class="cust-page-heading">
            <h1 class="page-title">客户管理</h1>
            <p class="page-subtitle">${isAdmin() ? '维护全部客户档案、跟进节奏与开发阶段，可查看其他业务账户名下客户' : '维护本人负责的客户档案、跟进节奏与开发阶段'}</p>
          </div>
          <div class="page-actions cust-page-actions">${headerActions()}</div>
        </div>
        <div class="cust-stats" id="cust-stats">${Array(8)
          .fill('<div class="stat-card cust-stat cust-skel-card"><span class="cust-skel"></span><span class="cust-skel cust-skel-sm"></span></div>')
          .join('')}</div>
        <div class="card cust-list-card">
          <div class="card-body cust-filter-body">${filtersHtml()}</div>
          <div id="cust-list-area" class="cust-list-area">${tableSkeleton()}</div>
        </div>`;
      fillOwnerFilter();
    }

    function headerActions() {
      const btns = [];
      if (can('can_import')) {
        btns.push(`<button type="button" class="btn btn-secondary" data-cust-action="template">${ic('download', 15)} 下载模板</button>`);
        btns.push(`<button type="button" class="btn btn-secondary" data-cust-action="import">${ic('upload', 15)} Excel 导入</button>`);
      }
      if (can('can_export')) {
        btns.push(`<button type="button" class="btn btn-secondary" data-cust-action="export">${ic('download', 15)} 导出 Excel</button>`);
      }
      if (isAdmin()) {
        btns.push(`<button type="button" class="btn btn-secondary" data-cust-action="recycle">${ic('restore', 15)} 回收站</button>`);
      }
      if (can('can_create_customer')) {
        btns.push(`<button type="button" class="btn btn-primary" data-cust-action="new">${ic('plus', 16)} 新增客户</button>`);
      }
      return btns.join('');
    }

    function filtersHtml() {
      const f = state.filters;
      const sortValue = state.sort + ':' + state.order;
      return `<div class="filter-bar cust-filter-bar">
        <div class="filter-row cust-filter-row">
          <div class="search-box cust-search">
            ${ic('search', 16)}
            <input class="cust-search-input" id="cust-search" type="search" value="${esc(f.search)}" placeholder="搜索公司 / 联系人 / 电话" autocomplete="off">
          </div>
          <button type="button" class="btn btn-primary cust-search-btn" data-cust-action="search">搜索</button>
          <select class="filter-select" data-cust-filter="customer_type" aria-label="客户性质">
            ${optionTags(typeList(), f.customer_type, '全部性质')}
          </select>
          <select class="filter-select" data-cust-filter="cooperation_status" aria-label="合作状态">
            ${optionTags(coopList(), f.cooperation_status, '全部合作状态')}
          </select>
          <select class="filter-select" data-cust-filter="coop_health" aria-label="合作健康度">
            ${optionTags(healthList(), f.coop_health, '全部健康度')}
          </select>
          ${
            isAdmin()
              ? `<select class="filter-select" id="cust-f-owner" data-cust-filter="owner_id" aria-label="负责人">
                   <option value="">全部负责人</option>
                 </select>`
              : ''
          }
          ${
            isAdmin() && teamOptions().length
              ? `<select class="filter-select" data-cust-filter="team_id" aria-label="团队">
                   ${optionTags(teamOptions().map((t) => ({ value: t.id, label: t.name })), f.team_id, '全部团队')}
                 </select>`
              : ''
          }
          <select class="filter-select" data-cust-filter="level" aria-label="客户等级">
            ${optionTags(levelList(), f.level, '全部等级')}
          </select>
          <select class="filter-select" data-cust-filter="source" aria-label="客户来源">
            ${optionTags(sourceNames(), f.source, '全部来源')}
          </select>
          <select class="filter-select" data-cust-filter="stage" aria-label="阶段">
            <option value="">全部阶段</option>
            <optgroup label="未合作 · 开发阶段">${optionTags(devStages(), f.stage, null)}</optgroup>
            <optgroup label="已合作 · 经营阶段">${optionTags(coopStages(), f.stage, null)}</optgroup>
          </select>
          <select class="filter-select" id="cust-f-follow" data-cust-filter="follow" aria-label="跟进状态">
            ${optionTags(['pending', 'overdue'].map((v) => ({ value: v, label: v === 'pending' ? '待跟进' : '已逾期' })), f.follow, '全部跟进状态')}
          </select>
          <select class="filter-select cust-sort-select" id="cust-sort" aria-label="排序">
            ${optionTags(
              [
                { value: 'next_follow_at:asc', label: '下次跟进（近→远）' },
                { value: 'last_follow_at:desc', label: '最近跟进（新→旧）' },
                { value: 'last_follow_at:asc', label: '最近跟进（旧→新）' },
                { value: 'monthly_volume:desc', label: '月均货量（高→低）' },
                { value: 'monthly_gp:desc', label: '月均毛利（高→低）' },
                { value: 'created_at:desc', label: '创建时间（新→旧）' },
                { value: 'created_at:asc', label: '创建时间（旧→新）' }
              ],
              sortValue,
              null
            )}
          </select>
          <button type="button" class="btn btn-ghost cust-reset-btn" data-cust-action="reset">${ic('refresh', 15)} 重置</button>
        </div>
      </div>`;
    }

    function tableSkeleton() {
      const rows = Array(7)
        .fill('<tr><td colspan="10"><span class="cust-skel"></span></td></tr>')
        .join('');
      return `<div class="table-wrap"><table class="data-table cust-table"><tbody>${rows}</tbody></table></div>`;
    }

    async function fillOwnerFilter() {
      if (!isAdmin()) return;
      const select = $('cust-f-owner');
      if (!select) return;
      try {
        const owners = await loadOwners();
        const current = select.value || state.filters.owner_id;
        select.innerHTML =
          `<option value="">全部负责人</option>` +
          owners
            .map(
              (u) =>
                `<option value="${esc(u.id)}"${String(u.id) === String(current) ? ' selected' : ''}>${esc(u.name || u.username)}（${esc(u.role_label || ROLE_LABELS[u.role] || u.role)}）</option>`
            )
            .join('');
      } catch (err) {
        /* 负责人下拉失败不阻塞列表 */
      }
    }

    function renderStats(summary) {
      const host = $('cust-stats');
      if (!host) return;
      const skeleton = Array(8)
        .fill('<div class="stat-card cust-stat cust-skel-card"><span class="cust-skel"></span><span class="cust-skel cust-skel-sm"></span></div>')
        .join('');
      if (!summary) {
        host.innerHTML = skeleton;
        return;
      }
      const items = [
        { label: '客户总数', value: summary.total, tone: 'blue', icon: 'users' },
        { label: '直客', value: summary.direct, tone: 'cyan', icon: 'briefcase', filter: ['customer_type', '直客'] },
        { label: '同行', value: summary.peer, tone: 'purple', icon: 'layers', filter: ['customer_type', '同行'] },
        { label: '已合作', value: summary.cooperating, tone: 'green', icon: 'checkCircle', filter: ['cooperation_status', '已合作'] },
        { label: '未合作', value: summary.developing, tone: 'sky', icon: 'target', filter: ['cooperation_status', '未合作'] },
        { label: '合作预警', value: summary.at_risk, tone: 'red', icon: 'alert', filter: ['coop_health', '预警'], hint: '合作健康度为「预警」的客户，点击筛选' },
        { label: '待跟进', value: summary.pending, tone: 'amber', icon: 'clock', filter: ['follow', 'pending'] },
        { label: '逾期跟进', value: summary.overdue, tone: 'red', icon: 'alert', filter: ['follow', 'overdue'] }
      ];
      host.innerHTML = items
        .map((it) => {
          const clickable = it.filter
            ? ` data-cust-action="quick-filter" data-key="${esc(it.filter[0])}" data-value="${esc(it.filter[1])}" title="点击筛选${esc(it.label)}客户"`
            : '';
          const cls = it.filter ? ' cust-stat-clickable' : '';
          const title = it.hint && !it.filter ? ` title="${esc(it.hint)}"` : '';
          return `<div class="stat-card cust-stat cust-tone-${it.tone}${cls}"${clickable}${title}>
            <span class="stat-icon cust-stat-icon">${ic(it.icon, 18)}</span>
            <div class="cust-stat-body">
              <span class="stat-value">${fmtNum(it.value || 0)}</span>
              <span class="stat-label">${esc(it.label)}</span>
            </div>
          </div>`;
        })
        .join('');
    }

    function nextFollowCell(c) {
      if (!c.next_follow_at) return DASH;
      const title = esc(fmtDT(c.next_follow_at));
      if (c.is_overdue) {
        return `<span class="cust-overdue" title="${title}">${esc(fmtDate(c.next_follow_at))}<span class="cust-mini-tag">逾期</span></span>`;
      }
      if (c.is_today) {
        return `<span class="cust-today" title="${title}">${esc(fmtDate(c.next_follow_at))}<span class="cust-mini-tag">今日</span></span>`;
      }
      return `<span title="${title}">${esc(fmtDate(c.next_follow_at))}</span>`;
    }

    function rowActions(c) {
      const perms = c.permissions || {};
      const out = [`<a class="btn btn-ghost btn-sm" href="#/customers/${c.id}">查看</a>`];
      if (perms.can_edit !== false) {
        out.push(`<button type="button" class="btn btn-ghost btn-sm" data-cust-action="edit" data-id="${c.id}">编辑</button>`);
      }
      if (perms.can_transfer) {
        out.push(`<button type="button" class="btn btn-ghost btn-sm" data-cust-action="transfer" data-id="${c.id}">转交</button>`);
      }
      if (perms.can_delete) {
        out.push(`<button type="button" class="btn btn-ghost btn-sm cust-danger" data-cust-action="delete" data-id="${c.id}">删除</button>`);
      }
      return out.join('');
    }

    function listRowHtml(c) {
      const isCoop = c.cooperation_status === '已合作';
      const statusCell = `<div class="cust-status-cell">
        ${coopBadge(c.cooperation_status)}
        ${isCoop && c.coop_health ? `<span class="cust-status-sub">${healthBadge(c.coop_health)}</span>` : ''}
      </div>`;
      return `<tr>
        <td><span class="cust-code">${esc(c.code)}</span></td>
        <td><div class="cust-company-cell">
          <a class="cust-company" href="#/customers/${c.id}" title="${esc(c.company_name)}">${esc(c.company_name)}</a>
          ${c.last_followup_content ? `<span class="cust-sub cust-ellipsis" title="${esc(c.last_followup_content)}">${esc(c.last_followup_content)}</span>` : `<span class="cust-sub">${esc(c.contact_name || '')}${c.phone ? ' · ' + esc(c.phone) : ''}</span>`}
        </div></td>
        <td>${typeBadge(c.customer_type)}</td>
        <td>${statusCell}</td>
        <td>${stageBadge(c.stage)}</td>
        <td class="ff-num">${volumeText(c)}</td>
        <td class="ff-num">${gpText(c)}</td>
        <td class="cust-col-owner"><div class="cust-owner-cell">
          ${avatar(c.owner_name, 26)}
          <div class="cust-owner-info">
            <span>${esc(c.owner_name || '—')}</span>
            ${c.team_name ? `<span class="cust-sub">${esc(c.team_name)}</span>` : ''}
          </div>
        </div></td>
        <td class="cust-col-next">${nextFollowCell(c)}</td>
        <td class="cust-col-actions"><div class="table-actions cust-row-actions">${rowActions(c)}</div></td>
      </tr>`;
    }

    function renderTable(data) {
      const listEl = $('cust-list-area');
      if (!listEl) return;
      const customers = (data && data.customers) || [];
      const pagination = (data && data.pagination) || { page: 1, page_size: state.page_size, total: customers.length, pages: 1 };
      const hasFilter = Object.keys(state.filters).some((k) => state.filters[k] !== '') || state.sort !== 'created_at' || state.order !== 'desc';
      if (!customers.length) {
        listEl.innerHTML = `<div class="cust-empty">${emptyState({
          title: hasFilter ? '没有找到符合筛选条件的客户' : '还没有客户',
          description: hasFilter ? '试试调整搜索关键字或筛选条件' : '点击右上角「新增客户」或使用 Excel 导入批量创建客户',
          actionHtml: hasFilter
            ? `<button type="button" class="btn btn-secondary btn-sm" data-cust-action="reset">清空筛选</button>`
            : `<button type="button" class="btn btn-primary btn-sm" data-cust-action="new">${ic('plus', 15)} 新增客户</button>`
        })}</div>`;
        return;
      }
      listEl.innerHTML = `<div class="table-wrap cust-table-wrap">
        <table class="data-table cust-table">
          <thead><tr>
            <th>客户编号</th><th>公司名称</th><th>性质</th><th>合作状态</th><th>阶段</th>
            <th class="ff-num">月均货量</th><th class="ff-num">月均毛利</th>
            <th class="cust-col-owner">负责人</th><th class="cust-col-next">下次跟进</th><th class="cust-col-actions">操作</th>
          </tr></thead>
          <tbody>${customers.map(listRowHtml).join('')}</tbody>
        </table>
      </div>
      <div class="table-footer cust-table-footer">
        <div class="cust-footer-left">
          <label class="cust-page-size muted text-sm">每页
            <select class="filter-select" id="cust-page-size">
              ${optionTags([20, 50, 100].map((n) => ({ value: n, label: String(n) })), state.page_size, null)}
            </select>
            条
          </label>
        </div>
        <div class="cust-pagination">${CRM.ui.paginationHTML(pagination)}</div>
      </div>`;
      const pgEl = listEl.querySelector('.cust-pagination');
      if (pgEl && CRM.ui.bindPagination) {
        CRM.ui.bindPagination(pgEl, (p) => {
          state.page = p;
          load();
        });
      }
    }

    /* ---------------- 数据加载 ---------------- */
    async function load() {
      const seq = ++loadSeq;
      const listEl = $('cust-list-area');
      if (listEl) listEl.innerHTML = tableSkeleton();
      try {
        const res = await CRM.api.get('/api/customers', currentParams());
        if (seq !== loadSeq) return; /* 已有更新的请求，丢弃旧结果 */
        lastData = res || {};
        renderStats(lastData.summary || {});
        renderTable(lastData);
      } catch (err) {
        if (seq !== loadSeq) return;
        const el = $('cust-list-area');
        if (el) el.innerHTML = `<div class="cust-state-wrap">${errorState(err, 'reload')}</div>`;
        renderStats(null);
        notifyError(err);
      }
    }

    function currentParams() {
      const params = {};
      Object.keys(state.filters).forEach((key) => {
        if (state.filters[key] !== '' && state.filters[key] != null) params[key] = state.filters[key];
      });
      params.sort = state.sort;
      params.order = state.order;
      params.page = state.page;
      params.page_size = state.page_size;
      return params;
    }

    function findCustomer(id) {
      const list = (lastData && lastData.customers) || [];
      return list.find((c) => String(c.id) === String(id)) || null;
    }

    /* ---------------- 交互 ---------------- */
    async function onClick(ev) {
      const btn = ev.target.closest('[data-cust-action]');
      if (!btn || !page.contains(btn)) return;
      const action = btn.dataset.custAction;
      if (action === 'search') return doSearch();
      if (action === 'reset') return resetFilters();
      if (action === 'reload') return load();
      if (action === 'new') return openCustomerForm({ onSaved: () => load() });
      if (action === 'template') return downloadTemplate();
      if (action === 'import') return openImportWizard(() => load());
      if (action === 'export') return exportExcel();
      if (action === 'recycle') return openRecycleBin(() => load());
      if (action === 'quick-filter') {
        const key = btn.dataset.key;
        const value = btn.dataset.value || '';
        if (!Object.prototype.hasOwnProperty.call(state.filters, key)) return;
        /* 再点一次取消该筛选 */
        state.filters[key] = state.filters[key] === value ? '' : value;
        state.page = 1;
        const select = page.querySelector('[data-cust-filter="' + key + '"]');
        if (select) select.value = state.filters[key];
        if (key === 'follow') {
          const fSelect = $('cust-f-follow');
          if (fSelect) fSelect.value = state.filters.follow;
        }
        return load();
      }
      if (action === 'quick-follow') {
        state.filters.follow = btn.dataset.follow || '';
        state.page = 1;
        const select = $('cust-f-follow');
        if (select) select.value = state.filters.follow;
        return load();
      }
      if (action === 'quick-stage') {
        const target = btn.dataset.stage || '';
        state.filters.stage = state.filters.stage === target ? '' : target;
        state.page = 1;
        const select = page.querySelector('[data-cust-filter="stage"]');
        if (select) select.value = state.filters.stage;
        return load();
      }
      if (action === 'edit') {
        const customer = findCustomer(btn.dataset.id);
        if (customer) openCustomerForm({ customer, onSaved: () => load() });
        return;
      }
      if (action === 'transfer') {
        const customer = findCustomer(btn.dataset.id);
        if (customer) openTransferModal(customer, () => load());
        return;
      }
      if (action === 'delete') {
        const customer = findCustomer(btn.dataset.id);
        if (customer) deleteCustomer(customer, () => load());
      }
    }

    function onChange(ev) {
      const target = ev.target;
      if (target.id === 'cust-page-size') {
        state.page_size = Number(target.value) || 20;
        state.page = 1;
        load();
        return;
      }
      if (target.id === 'cust-sort' || target.dataset.custSort) {
        const pair = String(target.value || 'created_at:desc').split(':');
        state.sort = ['last_follow_at', 'monthly_volume', 'monthly_gp', 'next_follow_at'].indexOf(pair[0]) >= 0 ? pair[0] : 'created_at';
        state.order = pair[1] === 'asc' ? 'asc' : 'desc';
        state.page = 1;
        load();
        return;
      }
      const filterKey = target.dataset.custFilter;
      if (filterKey && Object.prototype.hasOwnProperty.call(state.filters, filterKey)) {
        state.filters[filterKey] = target.value;
        state.page = 1;
        load();
      }
    }

    function onKeydown(ev) {
      if (ev.key !== 'Enter') return;
      if (ev.target && ev.target.id === 'cust-search') {
        ev.preventDefault();
        doSearch();
      }
    }

    function doSearch() {
      const input = $('cust-search');
      state.filters.search = input ? input.value.trim() : '';
      state.page = 1;
      load();
    }

    function resetFilters() {
      Object.keys(state.filters).forEach((key) => {
        state.filters[key] = '';
      });
      state.sort = 'created_at';
      state.order = 'desc';
      state.page = 1;
      paint();
      load();
    }

    async function downloadTemplate() {
      try {
        await CRM.api.download('/api/customers/import/template', '国际物流CRM客户导入模板.xlsx');
        toast('导入模板下载已开始');
      } catch (err) {
        notifyError(err);
      }
    }

    async function exportExcel() {
      const params = new URLSearchParams();
      Object.keys(state.filters).forEach((key) => {
        if (state.filters[key] !== '' && state.filters[key] != null) params.set(key, state.filters[key]);
      });
      params.set('sort', state.sort);
      params.set('order', state.order);
      const filename = `国际物流CRM客户_${(todayStr() || '').replace(/-/g, '')}.xlsx`;
      toast('正在按当前筛选条件导出…', 'info');
      try {
        await CRM.api.download('/api/customers/export?' + params.toString(), filename);
        toast('导出文件已开始下载');
      } catch (err) {
        notifyError(err);
      }
    }
  }

  function stripNewQuery() {
    try {
      if (window.history && history.replaceState) history.replaceState(null, '', '#/customers');
    } catch (err) {
      /* ignore */
    }
  }

  /* =====================================================================
   * 客户详情页 #/customers/:id
   * =================================================================== */
  function renderDetail(container, route) {
    container.innerHTML = '';
    const page = document.createElement('div');
    page.className = 'page cust-page cust-detail-page';
    container.appendChild(page);
    const customerId = Number(route && route.params && route.params.id);
    let data = null;
    let loading = false;

    page.innerHTML = detailSkeleton();
    page.addEventListener('click', onClick);
    load();

    async function load() {
      if (loading) return;
      loading = true;
      try {
        const res = await CRM.api.get('/api/customers/' + customerId);
        if (!res || !res.customer) throw new Error('客户数据为空');
        data = res;
        paint();
        if (CRM.setPageTitle) CRM.setPageTitle('客户详情', data.customer.company_name);
      } catch (err) {
        page.innerHTML = detailError(err);
        notifyError(err);
      } finally {
        loading = false;
      }
    }

    /* ---------------- 渲染 ---------------- */
    function paint() {
      const customer = data.customer;
      page.innerHTML = `<div class="page-header cust-detail-header">
          <div class="cust-detail-heading">
            <button type="button" class="btn btn-ghost btn-sm cust-back" data-cust-detail-action="back">${ic('back', 15)} 返回列表</button>
            <div class="cust-title-line">
              <h1 class="page-title">${esc(customer.company_name)}</h1>
              <span class="cust-code">${esc(customer.code)}</span>
            </div>
            <div class="cust-badge-line">${typeBadge(customer.customer_type)} ${coopBadge(customer.cooperation_status)} ${stageBadge(customer.stage)} ${customer.cooperation_status === '已合作' ? healthBadge(customer.coop_health) : ''} ${levelBadge(customer.level)}</div>
            <div class="cust-detail-meta">
              <span class="cust-meta-item">${avatar(customer.owner_name, 26)} 负责人 ${esc(customer.owner_name || '—')}</span>
              <span class="cust-meta-item">${ic('users', 14)} 团队 ${esc(customer.team_name || '未分配')}</span>
              <span class="cust-meta-item">${ic('user', 14)} 原始开发人 ${esc(customer.original_developer_name || '—')}</span>
            </div>
          </div>
          <div class="page-actions cust-page-actions">${headerActions(customer)}</div>
        </div>
        <div class="cust-detail-section">${infoCard(data)}</div>
        <div class="pf-detail-section">${profile().profileCard ? profile().profileCard(customer, (customer.permissions || {}).can_edit !== false) : ''}</div>
        <div class="cust-detail-grid">
          <div class="cust-detail-main">
            ${profile().recordsCard ? profile().recordsCard(data, (customer.permissions || {}).can_followup !== false) : ''}
            ${otherRecordsCard(data)}
            ${stageCard(data)}
          </div>
          <div class="cust-detail-side">
            ${tasksCard(data)}
            ${transfersCard(data)}
            ${logsCard(data)}
          </div>
        </div>`;
    }

    function headerActions(customer) {
      const perms = customer.permissions || {};
      const btns = [];
      if (perms.can_edit !== false) {
        btns.push(`<button type="button" class="btn btn-secondary" data-cust-detail-action="edit">${ic('edit', 15)} 编辑</button>`);
      }
      if (perms.can_transfer) {
        btns.push(`<button type="button" class="btn btn-secondary" data-cust-detail-action="transfer">${ic('transfer', 15)} 转交</button>`);
      }
      if (perms.can_delete) {
        btns.push(`<button type="button" class="btn btn-secondary cust-danger" data-cust-detail-action="delete">${ic('trash', 15)} 删除</button>`);
      }
      if (perms.can_followup !== false) {
        const isCoop = customer.cooperation_status === '已合作';
        btns.push(`<button type="button" class="btn btn-primary" data-cust-detail-action="add-record">${ic('plus', 16)} ${isCoop ? '记录合作情况' : '记录开发过程'}</button>`);
      }
      return btns.join('');
    }

    function infoItem(label, value, cls) {
      return `<div class="cust-info-item${cls ? ' ' + cls : ''}">
        <span class="cust-info-label">${esc(label)}</span>
        <div class="cust-info-value">${value}</div>
      </div>`;
    }

    function followState(c) {
      if (!c.next_follow_at) return `<span class="muted">未设置下次跟进</span>`;
      const time = dateTimeText(c.next_follow_at);
      if (c.is_overdue) return `<span class="cust-overdue">${time}<span class="cust-mini-tag">已逾期</span></span>`;
      if (c.is_today) return `<span class="cust-today">${time}<span class="cust-mini-tag">今日</span></span>`;
      return time;
    }

    function infoCard(d) {
      const c = d.customer;
      const followCount = (d.followups || []).length;
      const summary = d.record_summary || {};
      const link = (href, label, cls) => `<a class="cust-link${cls ? ' ' + cls : ''}" href="${esc(href)}">${esc(label)}</a>`;
      return `<section class="card cust-card">
        <div class="card-head">
          <div>
            <h2 class="card-title">客户档案</h2>
            <p class="card-subtitle muted text-sm">创建于 ${esc(fmtDT(c.created_at))} · 创建人 ${esc(c.creator_name || '—')} · 决策联系人 ${esc(c.contact_name || '未填写')}</p>
          </div>
        </div>
        <div class="card-body">
          <div class="cust-info-grid">
            ${infoItem('客户编号', `<span class="cust-code">${esc(c.code)}</span>`)}
            ${infoItem('客户性质', typeBadge(c.customer_type))}
            ${infoItem('合作状态', coopBadge(c.cooperation_status))}
            ${infoItem(c.cooperation_status === '已合作' ? '合作阶段' : '开发阶段', stageBadge(c.stage))}
            ${infoItem('合作健康度', c.cooperation_status === '已合作' ? healthBadge(c.coop_health) : '<span class="muted">未合作不适用</span>')}
            ${infoItem('客户等级', levelBadge(c.level))}
            ${infoItem('联系人', val(c.contact_name))}
            ${infoItem('职位', val(c.position))}
            ${infoItem('联系电话', c.phone ? link('tel:' + c.phone, c.phone) : DASH)}
            ${infoItem('微信 / 社交', val(c.wechat))}
            ${infoItem('邮箱', c.email ? link('mailto:' + c.email, c.email) : DASH)}
            ${infoItem('公司官网', c.website ? `<a class="cust-link cust-link-external" href="${esc(c.website)}" target="_blank" rel="noopener noreferrer">${esc(c.website)}${ic('external', 13)}</a>` : DASH)}
            ${infoItem('公司所在城市', val(c.city))}
            ${infoItem('客户来源', val(c.source))}
            ${infoItem('负责人', `<span class="cust-owner-inline">${avatar(c.owner_name, 24)} ${esc(c.owner_name || '—')}</span>`)}
            ${infoItem('所属团队', val(c.team_name))}
            ${infoItem('原始开发人', val(c.original_developer_name))}
            ${infoItem('月均货量', freight().volumeText ? freight().volumeText(c) : DASH)}
            ${infoItem('月均毛利', freight().gpText ? freight().gpText(c) : DASH)}
            ${infoItem('合作船司', c.carriers && c.carriers.length ? c.carriers.map((x) => `<span class="pf-chip">${esc(x)}</span>`).join('') : DASH)}
            ${infoItem('最近跟进', `${dateTimeText(c.last_follow_at)}${followCount ? `<span class="cust-sub-inline">共 ${fmtNum(followCount)} 次记录</span>` : ''}`)}
            ${infoItem('下次跟进', followState(c))}
            ${infoItem('记录概况', `开发 ${fmtNum(summary.dev_count || 0)} · 合作 ${fmtNum(summary.coop_count || 0)}${summary.objection_count ? ` · 卡点 ${fmtNum(summary.objection_count)}` : ''}`)}
            ${infoItem('更新时间', dateTimeText(c.updated_at))}
          </div>
          <div class="cust-remark-box">
            <span class="cust-info-label">备注</span>
            <div class="cust-remark">${c.remark ? esc(c.remark) : '<span class="muted">暂无备注</span>'}</div>
          </div>
        </div>
      </section>`;
    }

    /** 另一种记录归档：转合作后开发过程仍可回看，退回开发后合作记录仍可回看 */
    function otherRecordsCard(d) {
      if (!profile().recordsCard) return '';
      const c = d.customer;
      const current = c.cooperation_status === '已合作' ? '合作' : '开发';
      const other = current === '合作' ? '开发' : '合作';
      const list = (d.followups || []).filter((r) => (r.kind || '开发') === other);
      if (!list.length) return '';
      const card = profile().recordsCard({ customer: c, followups: list, record_summary: d.record_summary }, false, other);
      return `<details class="cust-archive">
        <summary>${ic('clock', 14)} <span>${other === '开发' ? '历史开发过程' : '历史合作记录'}（${fmtNum(list.length)}）</span>
          <span class="muted text-sm">${current === '合作' ? '客户已转合作，开发过程留档备查' : '客户退回开发，合作记录留档备查'}</span></summary>
        <div class="cust-archive-body">${card}</div>
      </details>`;
    }

    function stageCard(d) {
      const c = d.customer;
      const status = c.cooperation_status || '未合作';
      const line = (label, list, active) => {
        const currentIndex = list.indexOf(c.stage);
        const steps = list
          .map((s, i) => {
            const cls = !active
              ? 'idle'
              : currentIndex < 0
                ? ''
                : i < currentIndex
                  ? 'done'
                  : i === currentIndex
                    ? 'current'
                    : '';
            return `<div class="cust-stage-step ${cls}">
              <span class="cust-stage-dot"></span>
              <span class="cust-stage-name">${esc(s)}</span>
            </div>`;
          })
          .join('');
        return `<div class="cust-stage-line${active ? ' is-active' : ''}">
          <span class="cust-stage-line-label">${esc(label)}</span>
          <div class="cust-stage-steps">${steps}</div>
        </div>`;
      };
      const track = line('未合作', devStages(), status === '未合作') + line('已合作', coopStages(), status === '已合作');
      const history = (d.stage_history || []).slice().reverse();
      return `<section class="card cust-card">
        <div class="card-head">
          <div>
            <h2 class="card-title">${status === '已合作' ? '合作阶段' : '开发阶段'}</h2>
            <p class="card-subtitle muted text-sm">当前「${esc(status)} · ${esc(c.stage)}」，完整链路共 ${devStages().length + coopStages().length} 个阶段，每次变更都会记录操作人与时间</p>
          </div>
          ${
            (c.permissions || {}).can_edit !== false
              ? `<div class="card-actions"><button type="button" class="btn btn-secondary btn-sm" data-cust-detail-action="change-stage">${ic('target', 14)} 变更阶段</button></div>`
              : ''
          }
        </div>
        <div class="card-body">
          <div class="cust-stage-track cust-stage-track-split">${track}</div>
          <div class="cust-stage-current">${coopBadge(status)} ${stageBadge(c.stage)}<span class="muted text-sm">最近变更：${
            history.length ? esc(history[0].operator_name || '—') + ' · ' + esc(fmtDT(history[0].changed_at)) : '暂无变更记录'
          }</span></div>
          <div class="cust-stage-history">
            <h4 class="cust-sub-title">阶段变更记录</h4>
            ${
              history.length
                ? `<ul class="cust-timeline">${history
                    .map(
                      (h) => `<li class="cust-timeline-item">
                        <span class="cust-timeline-dot"></span>
                        <div class="cust-timeline-body">
                          <div class="cust-timeline-title">${h.from_stage ? esc(h.from_stage) : '初始阶段'} ${ic('arrowRight', 13)} <strong>${esc(h.to_stage)}</strong></div>
                          <div class="cust-timeline-meta">${esc(h.operator_name || '—')} · ${esc(fmtDT(h.changed_at))}</div>
                        </div>
                      </li>`
                    )
                    .join('')}</ul>`
                : `<p class="muted text-sm">暂无阶段变更记录</p>`
            }
          </div>
        </div>
      </section>`;
    }

    function tasksCard(d) {
      const tasks = d.tasks || [];
      const href = '#/tasks?customer_id=' + customerId;
      return `<section class="card cust-card">
        <div class="card-head">
          <div><h2 class="card-title">关联任务 <span class="cust-count">${fmtNum(tasks.length)}</span></h2></div>
          <div class="card-actions"><a class="btn btn-ghost btn-sm" href="${href}">查看任务页 ${ic('arrowRight', 13)}</a></div>
        </div>
        <div class="card-body">
          ${
            tasks.length
              ? `<div class="cust-task-list">${tasks
                  .map(
                    (t) => `<a class="cust-task" href="${href}">
                      <div class="cust-task-main">
                        <span class="cust-task-title">${esc(t.title)}</span>
                        <span class="cust-task-meta">${esc(t.owner_name || '—')} · 截止 ${esc(fmtDT(t.due_at))}</span>
                      </div>
                      <div class="cust-task-side">${taskBadge(t.status)}</div>
                    </a>`
                  )
                  .join('')}</div>`
              : `<p class="muted text-sm">暂无关联任务。<a class="cust-link" href="${href}">前往任务页创建</a></p>`
          }
        </div>
      </section>`;
    }

    function transfersCard(d) {
      const list = d.transfers || [];
      return `<section class="card cust-card">
        <div class="card-head">
          <div><h2 class="card-title">转交历史</h2></div>
        </div>
        <div class="card-body">
          <div class="cust-origin">原始开发人：<strong>${esc(d.customer.original_developer_name || '—')}</strong></div>
          ${
            list.length
              ? `<ul class="cust-transfer-list">${list
                  .map(
                    (t) => `<li class="cust-transfer-item">
                      <div class="cust-transfer-line">${esc(t.from_owner_name || '—')} ${ic('arrowRight', 13)} <strong>${esc(t.to_owner_name || '—')}</strong></div>
                      <div class="cust-transfer-meta">${esc(t.operator_name || '—')} 操作 · ${esc(fmtDT(t.transferred_at))}</div>
                      ${t.reason ? `<div class="cust-transfer-reason">原因：${esc(t.reason)}</div>` : ''}
                    </li>`
                  )
                  .join('')}</ul>`
              : `<p class="muted text-sm">客户尚未发生过转交，负责人与原始开发人一致。</p>`
          }
        </div>
      </section>`;
    }

    const ACTION_LABELS = {
      create_customer: '创建客户',
      update_customer: '编辑客户',
      stage_change: '变更阶段',
      cooperation_status_change: '合作状态变更',
      delete_customer: '删除客户',
      restore_customer: '恢复客户',
      transfer_customer: '转交客户',
      reclaim_customer: '离职回收',
      create_followup: '新增记录',
      import_customers: '导入客户',
      export_customers: '导出客户',
      create_quote: '新增报价',
      update_quote: '编辑报价',
      delete_quote: '删除报价',
      create_shipment: '新增出货',
      update_shipment: '编辑出货',
      delete_shipment: '删除出货'
    };
    const FIELD_LABELS = {
      company_name: '公司名称',
      customer_type: '客户性质',
      cooperation_status: '合作状态',
      coop_health: '合作健康度',
      profile: '客户画像',
      contact_name: '联系人',
      position: '职位',
      phone: '联系电话',
      wechat: '微信/社交',
      email: '邮箱',
      website: '公司官网',
      city: '城市',
      source: '来源',
      level: '等级',
      stage: '阶段',
      next_follow_at: '下次跟进',
      remark: '备注',
      owner_id: '负责人',
      team_id: '团队',
      carriers: '合作船司',
      monthly_volume: '月均货量',
      volume_unit: '货量单位',
      monthly_gp: '月均毛利',
      currency: '币种',
      incoterms: '贸易条款',
      payment_term: '付款方式',
      credit_days: '账期',
      value_services: '增值服务'
    };
    function logDetailText(log) {
      const d = log.detail || {};
      switch (log.action) {
        case 'stage_change':
          return `${d.from || '—'} → ${d.to || '—'}`;
        case 'cooperation_status_change':
          return `${d.from || '未合作'} → ${d.to || '已合作'}`;
        case 'transfer_customer':
        case 'reclaim_customer':
          return `${d.from_owner || '—'} → ${d.to_owner || '—'}${d.reason ? '（' + d.reason + '）' : ''}`;
        case 'update_customer':
          return Object.keys(d)
            .map((key) => {
              const change = d[key] || {};
              return `${FIELD_LABELS[key] || key}：${change.from == null || change.from === '' ? '空' : change.from} → ${change.to == null || change.to === '' ? '空' : change.to}`;
            })
            .join('；');
        case 'create_customer':
          return `创建客户 ${d.company || ''}${d.owner ? '，负责人 ' + d.owner : ''}`;
        case 'delete_customer':
        case 'restore_customer':
          return `客户 ${d.company || ''}`;
        case 'create_followup':
          return `${d.method || ''}${d.follow_time ? ' · ' + d.follow_time : ''}`;
        case 'import_customers':
          return `成功 ${d.success || 0} 条，跳过 ${d.skipped || 0} 条，失败 ${d.failed || 0} 条`;
        case 'create_quote':
          return `${d.quote_no || ''} · ${d.container || ''} · 海运费 ${d.freight || 0} · ${d.status || ''}`;
        case 'update_quote':
          return `${d.quote_no || ''} · 状态 ${(d.status && d.status.from) || '—'} → ${(d.status && d.status.to) || '—'}`;
        case 'delete_quote':
          return `${d.quote_no || ''}`;
        case 'create_shipment':
          return `${d.booking_no || ''} · ${d.container || ''} × ${d.qty || 0} · ${d.status || ''}`;
        case 'update_shipment':
          return `${d.booking_no || ''} · 状态 ${(d.status && d.status.from) || '—'} → ${(d.status && d.status.to) || '—'}`;
        case 'delete_shipment':
          return `${d.booking_no || ''}`;
        default:
          return '';
      }
    }
    function logsCard(d) {
      const logs = d.logs || [];
      return `<section class="card cust-card">
        <div class="card-head">
          <div><h2 class="card-title">操作日志</h2></div>
        </div>
        <div class="card-body cust-log-body">
          ${
            logs.length
              ? `<ul class="cust-log-list">${logs
                  .map((log) => {
                    const detail = logDetailText(log);
                    return `<li class="cust-log-item">
                      <div class="cust-log-top">
                        <span class="cust-log-action">${esc(ACTION_LABELS[log.action] || log.action)}</span>
                        <span class="cust-log-time">${esc(fmtDT(log.created_at))}</span>
                      </div>
                      <div class="cust-log-meta">${esc(log.actor_name || '—')}${detail ? ' · ' + esc(detail) : ''}</div>
                    </li>`;
                  })
                  .join('')}</ul>`
              : `<p class="muted text-sm">暂无操作日志</p>`
          }
        </div>
      </section>`;
    }

    /* ---------------- 状态视图 ---------------- */
    function detailSkeleton() {
      return `<div class="cust-detail-skel">
        <div class="cust-skel cust-skel-title"></div>
        <div class="cust-skel cust-skel-line"></div>
        <div class="cust-detail-grid">
          <div class="cust-detail-main"><div class="card cust-card"><div class="card-body">${'<span class="cust-skel"></span>'.repeat(6)}</div></div></div>
          <div class="cust-detail-side"><div class="card cust-card"><div class="card-body">${'<span class="cust-skel"></span>'.repeat(4)}</div></div></div>
        </div>
      </div>`;
    }

    function detailError(err) {
      const notFound = err && err.status === 404;
      return `<div class="cust-state cust-state-error cust-detail-error">
        <div class="cust-state-icon">${ic('alert', 28)}</div>
        <h3>${notFound ? '客户不存在或已删除' : '客户详情加载失败'}</h3>
        <p class="muted">${esc((err && err.message) || '请稍后重试')}</p>
        <div class="cust-state-actions">
          <button type="button" class="btn btn-secondary" data-cust-detail-action="back">${ic('back', 15)} 返回列表</button>
          <button type="button" class="btn btn-primary" data-cust-detail-action="reload">${ic('refresh', 15)} 重新加载</button>
        </div>
      </div>`;
    }

    /* ---------------- 交互 ---------------- */
    function onClick(ev) {
      const btn = ev.target.closest('[data-cust-detail-action]');
      if (!btn || !page.contains(btn)) return;
      const action = btn.dataset.custDetailAction;
      if (action === 'back') return CRM.router.go('/customers');
      if (action === 'reload') return load();
      if (!data) return;
      const customer = data.customer;
      if (action === 'edit') return openCustomerForm({ customer, onSaved: () => load() });
      if (action === 'transfer') return openTransferModal(customer, () => load());
      if (action === 'delete') return deleteCustomer(customer, () => CRM.router.go('/customers'));
      if (action === 'add-record' || action === 'add-followup') {
        return profile().openRecordModal ? profile().openRecordModal(customer, () => load()) : openFollowupModal(customer, () => load());
      }
      if (action === 'change-stage') return openStageModal(customer, () => load());
    }
  }

  /* =====================================================================
   * 新增跟进弹窗
   * =================================================================== */
  function openFollowupModal(customer, onDone) {
    /* 兼容旧入口：统一走 profile 模块的「开发过程 / 合作情况」记录弹窗 */
    if (profile().openRecordModal) return profile().openRecordModal(customer, onDone);
    return null;
  }

  /* =====================================================================
   * 变更阶段弹窗
   * =================================================================== */
  function openStageModal(customer, onDone) {
    const currentStatus = customer.cooperation_status || '未合作';
    const body = `<form id="cust-stage-form" class="cust-form" novalidate>
      <div class="cust-transfer-summary">
        <div class="cust-transfer-row"><span class="muted">客户</span><strong>${esc(customer.company_name)}</strong><span class="cust-code">${esc(customer.code || '')}</span></div>
        <div class="cust-transfer-row"><span class="muted">当前</span><span>${coopBadge(currentStatus)} ${stageBadge(customer.stage)}</span></div>
      </div>
      <div class="form-field">
        <label class="form-label" for="cust-stage-select">变更为 <span class="req">*</span></label>
        <select class="select" id="cust-stage-select" name="stage">
          <optgroup label="未合作 · 开发阶段">${optionTags(devStages(), customer.stage, null)}</optgroup>
          <optgroup label="已合作 · 经营阶段">${optionTags(coopStages(), customer.stage, null)}</optgroup>
        </select>
        <div class="form-hint">阶段与合作状态绑定：选到「试单中」及之后，客户会自动转为已合作；退回开发阶段会自动转回未合作。</div>
        <div class="form-error" data-error-for="stage"></div>
      </div>
      <div class="cust-note cust-note-info" id="cust-stage-note">
        ${ic('target', 16)}
        <span id="cust-stage-note-text">选择目标阶段后，系统会同步合作状态并写入变更记录与操作日志。</span>
      </div>
    </form>`;
    let modal = null;
    modal = CRM.ui.modal({
      title: '变更阶段',
      subtitle: '阶段进度会同步更新并自动留痕',
      size: 'sm',
      body: body,
      footer: `<button type="button" class="btn btn-secondary" id="cust-stage-cancel">取消</button>
               <button type="button" class="btn btn-primary" id="cust-stage-save">保存阶段</button>`,
      onMount(root) {
        defer(() => {
          const form = pick(root, 'cust-stage-form');
          const saveBtn = pick(root, 'cust-stage-save');
          const cancelBtn = pick(root, 'cust-stage-cancel');
          if (cancelBtn) cancelBtn.onclick = () => modal.close();
          if (!form || !saveBtn) return;
          const select = pick(root, 'cust-stage-select');
          const noteText = pick(root, 'cust-stage-note-text');
          const describe = () => {
            if (!select || !noteText) return;
            const target = select.value;
            const targetStatus = coopStages().indexOf(target) >= 0 ? '已合作' : '未合作';
            if (target === customer.stage) {
              noteText.textContent = '客户当前已处于该阶段，请选择其他阶段。';
              return;
            }
            noteText.textContent =
              targetStatus === currentStatus
                ? `阶段将更新为「${target}」，合作状态保持「${currentStatus}」。`
                : `阶段将更新为「${target}」，客户合作状态会同步切换为「${targetStatus}」。`;
          };
          if (select) {
            select.addEventListener('change', describe);
            describe();
          }
          saveBtn.onclick = async () => {
            const nextStage = select ? select.value : '';
            if (!nextStage) return;
            if (nextStage === customer.stage) {
              const errEl = form.querySelector('[data-error-for="stage"]');
              if (errEl) errEl.textContent = '客户当前已处于该阶段';
              return;
            }
            saveBtn.disabled = true;
            saveBtn.textContent = '保存中…';
            try {
              const res = await CRM.api.post('/api/customers/' + customer.id + '/stage', { stage: nextStage });
              toast((res && res.message) || '阶段已更新');
              modal.close();
              if (onDone) onDone(res || {});
            } catch (err) {
              notifyError(err);
              saveBtn.disabled = false;
              saveBtn.textContent = '保存阶段';
            }
          };
        });
      }
    });
  }

  /* =====================================================================
   * 页面注册
   * =================================================================== */
  CRM.pages.customers = {
    title: '客户管理',
    subtitle: '维护客户档案、开发过程与合作情况',
    render(container, route) {
      const params = (route && route.params) || {};
      if (params.id) return renderDetail(container, route);
      return renderList(container, route);
    }
  };
})();
