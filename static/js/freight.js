/* =========================================================================
 * 货代业务模块（报价 / 出货 / 航线画像）
 * 依赖：core.js 的 CRM.api / CRM.ui / CRM.store，由 customers.js 详情页调用
 * 说明：美线货代客户的核心经营对象是「报价」和「出货」，两者都挂在客户下，
 *       数据权限完全复用客户归属校验（后端 /api/quotes、/api/shipments）。
 * ========================================================================= */
(function () {
  'use strict';

  const CRM = (window.CRM = window.CRM || {});
  const esc = (v) => (CRM.ui && CRM.ui.esc ? CRM.ui.esc(v == null ? '' : String(v)) : String(v == null ? '' : v));
  const DASH = '<span class="ff-dash">—</span>';

  function meta() {
    return (CRM.store && CRM.store.meta) || {};
  }
  function listOf(key, fallback) {
    const v = meta()[key];
    return Array.isArray(v) && v.length ? v : fallback || [];
  }
  function icon(name, size) {
    return CRM.ui && CRM.ui.icon ? CRM.ui.icon(name, size || 15) : '';
  }
  /* 集装箱船图标：core 图标库没有航运图形，这里单独画一个，避免回退成圆点 */
  const SHIP_PATH = '<path d="M3 16h18l-2.2 4H5.2L3 16Z"/><path d="M6 16V9h9l3 4"/><path d="M8 9V5h3v4M13 9V6h2v3"/><path d="M12 20v2"/>';
  function shipIcon(size) {
    const s = size || 17;
    return `<svg class="ff-ship-ic" width="${s}" height="${s}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${SHIP_PATH}</svg>`;
  }
  function fmtNum(v, digits) {
    if (v == null || v === '') return '0';
    const n = Number(v);
    if (!isFinite(n)) return String(v);
    if (CRM.ui && CRM.ui.formatNumber && !digits) return CRM.ui.formatNumber(n);
    return n.toLocaleString('en-US', { maximumFractionDigits: digits == null ? 0 : digits });
  }
  function fmtDate(v) {
    if (!v) return '';
    return CRM.ui && CRM.ui.formatDate ? CRM.ui.formatDate(v) : String(v).slice(0, 10);
  }
  function todayStr() {
    return (CRM.store && CRM.store.today) || meta().today || '';
  }
  function money(v, currency) {
    const n = Number(v || 0);
    const sym = (currency || 'USD') === 'RMB' ? '¥' : '$';
    return sym + fmtNum(n, n % 1 ? 2 : 0);
  }

  /* ---------------- 徽章 ---------------- */
  function laneBadge(lane) {
    if (!lane) return DASH;
    return `<span class="ff-badge ff-lane-badge">${esc(lane)}</span>`;
  }

  function serviceBadge(mode) {
    if (!mode) return DASH;
    const cls = mode.indexOf('空运') >= 0 ? 'ff-service-air' : mode.indexOf('拼箱') >= 0 || mode.indexOf('LCL') >= 0 ? 'ff-service-lcl' : mode.indexOf('海外仓') >= 0 ? 'ff-service-wh' : 'ff-service-fcl';
    return `<span class="ff-badge ${cls}">${esc(mode)}</span>`;
  }

  function typeBadge(type) {
    if (!type) return DASH;
    const colors = meta().type_colors || {};
    const color = colors[type];
    const style = color ? ` style="--ff-c:${esc(color)}"` : '';
    return `<span class="ff-type-badge"${style}>${esc(type)}</span>`;
  }

  const QUOTE_COLORS = { 待回复: 'amber', 已接受: 'green', 已拒绝: 'red', 已过期: 'gray' };
  const SHIP_COLORS = { 已订舱: 'blue', 已放舱: 'cyan', 已开船: 'amber', 已到港: 'purple', 已签收: 'green', 已取消: 'gray' };
  function statusBadge(status, map) {
    if (!status) return DASH;
    const tone = map[status] || 'gray';
    return `<span class="ff-status ff-status-${tone}">${esc(status)}</span>`;
  }
  const quoteStatusBadge = (s) => statusBadge(s, QUOTE_COLORS);
  const shipmentStatusBadge = (s) => statusBadge(s, SHIP_COLORS);

  function volumeText(c) {
    const n = Number(c.monthly_volume || 0);
    if (!n) return DASH;
    return `<span class="ff-volume">${fmtNum(n, n % 1 ? 1 : 0)}<small>${esc(c.volume_unit || 'TEU')}</small></span>`;
  }

  function gpText(c) {
    const n = Number(c.monthly_gp || 0);
    if (!n) return DASH;
    return `<span class="ff-gp">${money(n, c.currency)}</span>`;
  }

  /* ---------------- 航线可视化 ---------------- */
  function laneVisual(c) {
    if (!c.pol && !c.pod && !c.lane) {
      return `<div class="ff-lane-empty">${icon('mapPin', 16)} 尚未填写主营航线，补充起运港与目的港后可生成航线视图</div>`;
    }
    const lane = c.lane || '美线';
    return `<div class="ff-lane">
      <div class="ff-lane-node">
        <span class="ff-lane-port">${esc(c.pol || '起运港待定')}</span>
        <span class="ff-lane-label">起运港 POL</span>
      </div>
      <div class="ff-lane-track">
        <span class="ff-lane-line"></span>
        <span class="ff-lane-chip">${esc(lane)}${c.service_mode ? ' · ' + esc(c.service_mode) : ''}</span>
        <span class="ff-lane-ship">${shipIcon(17)}</span>
      </div>
      <div class="ff-lane-node ff-lane-right">
        <span class="ff-lane-port">${esc(c.pod || '目的港待定')}</span>
        <span class="ff-lane-label">目的港 POD</span>
      </div>
    </div>`;
  }

  /* ---------------- 商务与结算（客户级） ---------------- */
  function profileCard(customer, canEdit) {
    const c = customer || {};
    const chips = (arr, cls) =>
      (arr && arr.length ? arr : []).map((v) => `<span class="ff-chip ${cls || ''}">${esc(v)}</span>`).join('') || DASH;
    const item = (label, value) =>
      `<div class="ff-profile-item"><span class="ff-profile-label">${esc(label)}</span><div class="ff-profile-value">${value}</div></div>`;
    return `<section class="card ff-card">
      <div class="card-head">
        <div>
          <h2 class="card-title">商务与结算</h2>
          <p class="card-subtitle muted text-sm">货量、毛利与结算条件用于评估客户价值与授信；单票航线在报价与出货记录中维护</p>
        </div>
        ${canEdit ? `<div class="card-actions"><button type="button" class="btn btn-secondary btn-sm" data-cust-detail-action="edit">${icon('edit', 14)} 完善信息</button></div>` : ''}
      </div>
      <div class="card-body">
        <div class="ff-profile-grid">
          ${item('客户性质', typeBadge(c.customer_type))}
          ${item('月均货量', volumeText(c))}
          ${item('月均毛利', gpText(c))}
          ${item('合作船司', chips(c.carriers, 'ff-chip-carrier'))}
          ${item('贸易条款', c.incoterms ? `<span class="ff-badge ff-term">${esc(c.incoterms)}</span>` : DASH)}
          ${item('付款方式', c.payment_term ? esc(c.payment_term) : DASH)}
          ${item('账期', c.credit_days ? `<strong>${c.credit_days}</strong> 天` : '<span class="muted">现结</span>')}
          ${item('增值服务', chips(c.value_services, 'ff-chip-service'))}
        </div>
      </div>
    </section>`;
  }

  /* ---------------- 报价记录 ---------------- */
  function quoteRow(q, canEdit) {
    const isAir = String(q.container_type || '').indexOf('空运') >= 0;
    const price = `${money(q.ocean_freight, q.currency)}${isAir ? '<small>/KG</small>' : ''}`;
    const validity = q.valid_until
      ? `${esc(fmtDate(q.valid_from) || '—')} ~ ${esc(fmtDate(q.valid_until))}`
      : DASH;
    const expired = q.status === '待回复' && q.valid_until && String(q.valid_until).slice(0, 10) < todayStr();
    const actions = canEdit
      ? `<div class="table-actions">
           <button type="button" class="btn btn-ghost btn-sm" data-ff-action="edit-quote" data-id="${q.id}">编辑</button>
           <button type="button" class="btn btn-ghost btn-sm ff-danger" data-ff-action="delete-quote" data-id="${q.id}">删除</button>
         </div>`
      : '';
    return `<tr>
      <td><span class="ff-code">${esc(q.quote_no || '—')}</span></td>
      <td><div class="ff-cell-main">${esc(q.container_type || '—')} <span class="ff-muted">· ${esc(q.carrier || '船司待定')}</span></div>
        <div class="ff-cell-sub">${esc(q.lane || '')}${q.pol ? ' · ' + esc(q.pol) + ' → ' + esc(q.pod || '') : ''}</div></td>
      <td class="ff-num">${price}${q.surcharge ? `<div class="ff-cell-sub" title="${esc(q.surcharge)}">${esc(q.surcharge)}</div>` : ''}</td>
      <td>${q.transit_days ? esc(q.transit_days) + ' 天' : DASH}</td>
      <td>${validity}${expired ? '<span class="ff-mini-tag">已过有效期</span>' : ''}</td>
      <td>${quoteStatusBadge(q.status)}</td>
      <td class="ff-col-actions">${actions}</td>
    </tr>`;
  }

  function quotesCard(d, canEdit) {
    const list = d.quotes || [];
    const summary = d.trade_summary || {};
    return `<section class="card ff-card" id="ff-quotes-card">
      <div class="card-head">
        <div>
          <h2 class="card-title">报价记录 <span class="ff-count">${fmtNum(list.length)}</span></h2>
          <p class="card-subtitle muted text-sm">已接受 ${fmtNum(summary.quote_accepted || 0)} · 待回复 ${fmtNum(summary.quote_pending || 0)}；报价有效期与状态影响跟进节奏</p>
        </div>
        ${canEdit ? `<div class="card-actions"><button type="button" class="btn btn-secondary btn-sm" data-cust-detail-action="add-quote">${icon('plus', 14)} 新增报价</button></div>` : ''}
      </div>
      <div class="card-body">
        ${list.length
          ? `<div class="table-wrap"><table class="data-table ff-table ff-quote-table">
              <thead><tr><th>报价单号</th><th>箱型 / 航线</th><th class="ff-num">海运费</th><th>航程</th><th>有效期</th><th>状态</th><th class="ff-col-actions">操作</th></tr></thead>
              <tbody>${list.map((q) => quoteRow(q, canEdit)).join('')}</tbody>
            </table></div>`
          : `<div class="ff-empty">${icon('file', 18)} 还没有报价记录，点击「新增报价」记录第一条美线报价。</div>`}
      </div>
    </section>`;
  }

  /* ---------------- 出货记录 ---------------- */
  function shipmentRow(s, canEdit) {
    const actions = canEdit
      ? `<div class="table-actions">
           <button type="button" class="btn btn-ghost btn-sm" data-ff-action="edit-shipment" data-id="${s.id}">编辑</button>
           <button type="button" class="btn btn-ghost btn-sm ff-danger" data-ff-action="delete-shipment" data-id="${s.id}">删除</button>
         </div>`
      : '';
    return `<tr>
      <td><span class="ff-code">${esc(s.booking_no || '—')}</span>
        <div class="ff-cell-sub">${esc(s.bl_no || '提单待出')}</div></td>
      <td><div class="ff-cell-main">${esc(s.carrier || '—')}</div>
        <div class="ff-cell-sub">${esc(s.vessel_voyage || '船名航次待定')}</div></td>
      <td><div class="ff-cell-main">${esc(s.pol || '—')} → ${esc(s.pod || '—')}</div>
        <div class="ff-cell-sub">${esc(s.container_type || '')} × ${esc(s.container_qty || 0)}</div></td>
      <td><div class="ff-cell-main">${esc(fmtDate(s.etd) || '—')}</div>
        <div class="ff-cell-sub">ETA ${esc(fmtDate(s.eta) || '—')}</div></td>
      <td>${shipmentStatusBadge(s.status)}</td>
      <td class="ff-num">${s.gp_amount ? money(s.gp_amount, s.currency) : DASH}</td>
      <td class="ff-col-actions">${actions}</td>
    </tr>`;
  }

  function shipmentsCard(d, canEdit) {
    const list = d.shipments || [];
    const summary = d.trade_summary || {};
    return `<section class="card ff-card" id="ff-shipments-card">
      <div class="card-head">
        <div>
          <h2 class="card-title">出货记录 <span class="ff-count">${fmtNum(list.length)}</span></h2>
          <p class="card-subtitle muted text-sm">在途 ${fmtNum(summary.shipment_active || 0)} 票 · 累计箱量 ${fmtNum(summary.container_total || 0)} · 累计毛利 ${money(summary.gp_total || 0, d.customer && d.customer.currency)}</p>
        </div>
        ${canEdit ? `<div class="card-actions"><button type="button" class="btn btn-secondary btn-sm" data-cust-detail-action="add-shipment">${icon('plus', 14)} 新增出货</button></div>` : ''}
      </div>
      <div class="card-body">
        ${list.length
          ? `<div class="table-wrap"><table class="data-table ff-table ff-ship-table">
              <thead><tr><th>订舱号 / 提单号</th><th>船司 / 船名航次</th><th>航线 / 箱型</th><th>ETD / ETA</th><th>状态</th><th class="ff-num">毛利</th><th class="ff-col-actions">操作</th></tr></thead>
              <tbody>${list.map((s) => shipmentRow(s, canEdit)).join('')}</tbody>
            </table></div>`
          : `<div class="ff-empty">${shipIcon(18)} 还没有出货记录，订舱后在这里登记订舱号、船名航次与 ETD/ETA。</div>`}
      </div>
    </section>`;
  }

  /* ---------------- 表单控件 ---------------- */
  function optionTags(list, selected, placeholder) {
    const out = [];
    const sel = selected == null ? '' : String(selected);
    if (placeholder != null) out.push(`<option value=""${sel === '' ? ' selected' : ''}>${esc(placeholder)}</option>`);
    (list || []).forEach((item) => {
      out.push(`<option value="${esc(item)}"${String(item) === sel ? ' selected' : ''}>${esc(item)}</option>`);
    });
    return out.join('');
  }
  function datalist(id, values) {
    return `<datalist id="${id}">${(values || []).map((v) => `<option value="${esc(v)}"></option>`).join('')}</datalist>`;
  }
  function field(label, inner, hint, full) {
    return `<div class="form-field${full ? ' full' : ''}">
      <label class="form-label">${esc(label)}</label>
      ${inner}
      ${hint ? `<div class="form-hint">${esc(hint)}</div>` : ''}
    </div>`;
  }
  function input(name, value, opts) {
    const o = opts || {};
    return `<input class="input" name="${name}" type="${o.type || 'text'}" value="${esc(value == null ? '' : value)}"
      ${o.placeholder ? `placeholder="${esc(o.placeholder)}"` : ''}${o.list ? ` list="${o.list}"` : ''}
      ${o.maxlength ? `maxlength="${o.maxlength}"` : ''}${o.step ? ` step="${o.step}"` : ''}>`;
  }
  function select(name, values, selected, placeholder) {
    return `<select class="select" name="${name}">${optionTags(values, selected, placeholder)}</select>`;
  }
  function errorSlot(name) {
    return `<div class="form-error" data-error-for="${name}"></div>`;
  }

  function collect(form) {
    const values = {};
    new FormData(form).forEach((v, k) => {
      values[k] = typeof v === 'string' ? v.trim() : v;
    });
    return values;
  }
  function clearErrors(form) {
    form.querySelectorAll('.form-error[data-error-for]').forEach((el) => (el.textContent = ''));
    form.querySelectorAll('.ff-invalid').forEach((el) => el.classList.remove('ff-invalid'));
    const g = form.querySelector('.ff-form-global');
    if (g) {
      g.hidden = true;
      g.textContent = '';
    }
  }
  function setError(form, name, msg) {
    const el = form.querySelector(`[data-error-for="${name}"]`);
    if (el) el.textContent = msg;
    const input = form.querySelector(`[name="${name}"]`);
    if (input) input.classList.add('ff-invalid');
  }
  function showGlobal(form, msg) {
    const g = form.querySelector('.ff-form-global');
    if (g) {
      g.hidden = false;
      g.textContent = msg;
    }
  }

  function customerDefaults(customer) {
    const c = customer || {};
    return {
      lane: '',
      pol: '',
      pod: '',
      service_mode: '',
      container_type: '',
      carrier: (c.carriers && c.carriers[0]) || '',
      currency: c.currency || 'USD'
    };
  }

  /* ---------------- 报价弹窗 ---------------- */
  function openQuoteModal(customer, quote, onDone) {
    const q = quote || {};
    const d = customerDefaults(customer);
    const isEdit = !!quote;
    const body = `<form class="ff-form cust-form" novalidate autocomplete="off">
      <div class="ff-form-section-title">报价条件</div>
      <div class="form-grid">
        ${field('主营航线', select('lane', listOf('lanes'), q.lane != null ? q.lane : d.lane, '请选择航线'))}
        ${field('服务方式', select('service_mode', listOf('service_modes'), q.service_mode != null ? q.service_mode : d.service_mode, '请选择服务方式'))}
        ${field('起运港', input('pol', q.pol != null ? q.pol : d.pol, { list: 'ff-pol-list', maxlength: 60, placeholder: '如 深圳盐田' }))}
        ${field('目的港', input('pod', q.pod != null ? q.pod : d.pod, { list: 'ff-pod-list', maxlength: 60, placeholder: '如 洛杉矶' }))}
        ${field('箱型 / 计费单位', input('container_type', q.container_type != null ? q.container_type : d.container_type, { list: 'ff-box-list', maxlength: 30, placeholder: '如 40HQ / 散货 CBM / 空运' }))}
        ${field('船司', select('carrier', listOf('carriers'), q.carrier != null ? q.carrier : d.carrier, '船司待定'))}
      </div>
      <div class="ff-form-section-title">价格与有效期</div>
      <div class="form-grid">
        ${field('海运费 / 单价', input('ocean_freight', q.ocean_freight != null ? q.ocean_freight : '', { type: 'number', step: '0.01', placeholder: '整柜按 USD/柜，空运按 USD/KG' }) + errorSlot('ocean_freight'))}
        ${field('币种', select('currency', listOf('currencies', ['USD', 'RMB']), q.currency || d.currency, null))}
        ${field('航程（天）', input('transit_days', q.transit_days != null ? q.transit_days : '', { type: 'number', step: '1', placeholder: '如 16' }))}
        ${field('报价状态', select('status', listOf('quote_statuses'), q.status || '待回复', null))}
        ${field('有效期起', input('valid_from', q.valid_from ? String(q.valid_from).slice(0, 10) : '', { type: 'date' }))}
        ${field('有效期止', input('valid_until', q.valid_until ? String(q.valid_until).slice(0, 10) : '', { type: 'date' }))}
        ${field('附加费说明', input('surcharge', q.surcharge || '', { maxlength: 300, placeholder: '如 含目的港 THC / PSS 另计' }), '', true)}
        ${field('备注', `<textarea class="textarea" name="remark" rows="2" maxlength="2000" placeholder="报价依据、舱位说明、客户特殊要求">${esc(q.remark || '')}</textarea>`, '', true)}
        <div class="form-error ff-form-global" hidden></div>
      </div>
      ${datalist('ff-pol-list', listOf('pol_options'))}
      ${datalist('ff-pod-list', listOf('pod_options'))}
      ${datalist('ff-box-list', listOf('container_types'))}
    </form>`;

    const modal = CRM.ui.modal({
      title: isEdit ? '编辑报价' : '新增报价',
      subtitle: `${customer.company_name} · ${customer.code || ''}`,
      size: 'lg',
      body,
      footer: `<button type="button" class="btn btn-secondary" data-ff-cancel>取消</button>
               <button type="button" class="btn btn-primary" data-ff-save>${isEdit ? '保存修改' : '保存报价'}</button>`,
      onMount(root) {
        const form = root.querySelector('.ff-form');
        const saveBtn = root.querySelector('[data-ff-save]');
        const cancelBtn = root.querySelector('[data-ff-cancel]');
        cancelBtn.onclick = () => modal.close();
        saveBtn.onclick = () => form.requestSubmit();
        form.addEventListener('submit', async (ev) => {
          ev.preventDefault();
          if (saveBtn.disabled) return;
          clearErrors(form);
          const v = collect(form);
          let ok = true;
          if (v.ocean_freight !== '' && !(Number(v.ocean_freight) >= 0)) {
            setError(form, 'ocean_freight', '海运费必须是不小于 0 的数字');
            ok = false;
          }
          if (v.valid_from && v.valid_until && v.valid_until < v.valid_from) {
            setError(form, 'valid_until', '有效期止不能早于有效期起');
            ok = false;
          }
          if (!ok) return;
          const payload = {
            lane: v.lane,
            pol: v.pol,
            pod: v.pod,
            service_mode: v.service_mode,
            container_type: v.container_type,
            carrier: v.carrier,
            ocean_freight: v.ocean_freight === '' ? 0 : Number(v.ocean_freight),
            currency: v.currency,
            surcharge: v.surcharge,
            transit_days: v.transit_days === '' ? 0 : Number(v.transit_days),
            valid_from: v.valid_from,
            valid_until: v.valid_until,
            status: v.status,
            remark: v.remark
          };
          saveBtn.disabled = true;
          const label = saveBtn.textContent;
          saveBtn.textContent = '保存中…';
          try {
            const res = isEdit
              ? await CRM.api.put('/api/quotes/' + quote.id, payload)
              : await CRM.api.post('/api/customers/' + customer.id + '/quotes', payload);
            CRM.ui.toast((res && res.message) || '报价已保存');
            modal.close();
            if (onDone) onDone(res || {});
          } catch (err) {
            showGlobal(form, (err && err.message) || '保存失败，请稍后重试');
            saveBtn.disabled = false;
            saveBtn.textContent = label;
          }
        });
      }
    });
  }

  /* ---------------- 出货弹窗 ---------------- */
  function openShipmentModal(customer, shipment, onDone) {
    const s = shipment || {};
    const d = customerDefaults(customer);
    const isEdit = !!shipment;
    const body = `<form class="ff-form cust-form" novalidate autocomplete="off">
      <div class="ff-form-section-title">订舱信息</div>
      <div class="form-grid">
        ${field('订舱号', input('booking_no', s.booking_no || '', { maxlength: 40, placeholder: '留空自动生成 BK 开头的编号' }))}
        ${field('提单号', input('bl_no', s.bl_no || '', { maxlength: 40, placeholder: '如 MATU2481937' }))}
        ${field('船司', select('carrier', listOf('carriers'), s.carrier || d.carrier, '请选择船司'))}
        ${field('船名航次', input('vessel_voyage', s.vessel_voyage || '', { maxlength: 80, placeholder: '如 MATSON OAHU 052E' }))}
        ${field('起运港', input('pol', s.pol != null ? s.pol : d.pol, { list: 'ff-pol-list', maxlength: 60 }))}
        ${field('目的港', input('pod', s.pod != null ? s.pod : d.pod, { list: 'ff-pod-list', maxlength: 60 }))}
      </div>
      <div class="ff-form-section-title">箱量与船期</div>
      <div class="form-grid">
        ${field('服务方式', select('service_mode', listOf('service_modes'), s.service_mode || d.service_mode, '请选择服务方式'))}
        ${field('箱型', input('container_type', s.container_type || d.container_type, { list: 'ff-box-list', maxlength: 30 }))}
        ${field('箱量', input('container_qty', s.container_qty != null ? s.container_qty : 1, { type: 'number', step: '1', placeholder: '1' }))}
        ${field('出货状态', select('status', listOf('shipment_statuses'), s.status || '已订舱', null))}
        ${field('ETD 开船日', input('etd', s.etd ? String(s.etd).slice(0, 10) : '', { type: 'date' }))}
        ${field('ETA 到港日', input('eta', s.eta ? String(s.eta).slice(0, 10) : '', { type: 'date' }))}
      </div>
      <div class="ff-form-section-title">结算</div>
      <div class="form-grid">
        ${field('本票毛利', input('gp_amount', s.gp_amount != null ? s.gp_amount : '', { type: 'number', step: '0.01' }) + errorSlot('gp_amount'))}
        ${field('币种', select('currency', listOf('currencies', ['USD', 'RMB']), s.currency || d.currency, null))}
        ${field('备注', `<textarea class="textarea" name="remark" rows="2" maxlength="2000" placeholder="目的港费用、客户特殊要求、异常情况">${esc(s.remark || '')}</textarea>`, '', true)}
        <div class="form-error ff-form-global" hidden></div>
      </div>
      ${datalist('ff-pol-list', listOf('pol_options'))}
      ${datalist('ff-pod-list', listOf('pod_options'))}
      ${datalist('ff-box-list', listOf('container_types'))}
    </form>`;

    const modal = CRM.ui.modal({
      title: isEdit ? '编辑出货记录' : '新增出货记录',
      subtitle: `${customer.company_name} · ${customer.code || ''}`,
      size: 'lg',
      body,
      footer: `<button type="button" class="btn btn-secondary" data-ff-cancel>取消</button>
               <button type="button" class="btn btn-primary" data-ff-save>${isEdit ? '保存修改' : '保存出货'}</button>`,
      onMount(root) {
        const form = root.querySelector('.ff-form');
        const saveBtn = root.querySelector('[data-ff-save]');
        const cancelBtn = root.querySelector('[data-ff-cancel]');
        cancelBtn.onclick = () => modal.close();
        saveBtn.onclick = () => form.requestSubmit();
        form.addEventListener('submit', async (ev) => {
          ev.preventDefault();
          if (saveBtn.disabled) return;
          clearErrors(form);
          const v = collect(form);
          let ok = true;
          if (v.container_qty !== '' && !(Number(v.container_qty) > 0)) {
            setError(form, 'container_qty', '箱量必须大于 0');
            ok = false;
          }
          if (v.etd && v.eta && v.eta < v.etd) {
            setError(form, 'eta', 'ETA 不能早于 ETD');
            ok = false;
          }
          if (!ok) return;
          const payload = {
            booking_no: v.booking_no,
            bl_no: v.bl_no,
            carrier: v.carrier,
            vessel_voyage: v.vessel_voyage,
            pol: v.pol,
            pod: v.pod,
            service_mode: v.service_mode,
            container_type: v.container_type,
            container_qty: v.container_qty === '' ? 1 : Number(v.container_qty),
            etd: v.etd,
            eta: v.eta,
            status: v.status,
            gp_amount: v.gp_amount === '' ? 0 : Number(v.gp_amount),
            currency: v.currency,
            remark: v.remark
          };
          saveBtn.disabled = true;
          const label = saveBtn.textContent;
          saveBtn.textContent = '保存中…';
          try {
            const res = isEdit
              ? await CRM.api.put('/api/shipments/' + shipment.id, payload)
              : await CRM.api.post('/api/customers/' + customer.id + '/shipments', payload);
            CRM.ui.toast((res && res.message) || '出货记录已保存');
            modal.close();
            if (onDone) onDone(res || {});
          } catch (err) {
            showGlobal(form, (err && err.message) || '保存失败，请稍后重试');
            saveBtn.disabled = false;
            saveBtn.textContent = label;
          }
        });
      }
    });
  }

  function confirmDelete(kind, item, onDone) {
    const label = kind === 'quote' ? '报价' : '出货';
    const ref = kind === 'quote' ? item.quote_no : item.booking_no;
    CRM.ui.confirm({
      title: `删除${label}记录`,
      message: `确认删除${label} ${ref || ''}？删除后不可恢复，客户档案与跟进记录不受影响。`,
      confirmText: '确认删除',
      danger: true
    }).then(async (yes) => {
      if (!yes) return;
      try {
        const path = kind === 'quote' ? '/api/quotes/' : '/api/shipments/';
        const res = await CRM.api.del(path + item.id);
        CRM.ui.toast((res && res.message) || `${label}记录已删除`);
        if (onDone) onDone(res || {});
      } catch (err) {
        CRM.ui.notifyError(err);
      }
    });
  }

  CRM.freight = {
    typeBadge,
    laneBadge,
    serviceBadge,
    quoteStatusBadge,
    shipmentStatusBadge,
    volumeText,
    gpText,
    laneVisual,
    profileCard,
    quotesCard,
    shipmentsCard,
    quoteRow,
    shipmentRow,
    openQuoteModal,
    openShipmentModal,
    confirmDelete
  };
  // 供 customers.js 复用简单的金额格式化
  CRM.money = money;
})();
