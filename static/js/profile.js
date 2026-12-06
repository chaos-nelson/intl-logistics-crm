/* 客户画像与合作／开发记录
 *
 * 两类客户看的东西不一样：
 *  - 直客看“货”：主做平台、主营产品、主要出口国家、出货量、出货频率、决策人、现合作货代、主要特点；
 *  - 同行看“线路与资源”：主做线路、货物类型、合作模式、月出货量、决策人、合作货代、合作风险点。
 * 两种画像都支持用户自己加「自定义描述」项（核心字段覆盖不到的，比如旺季月份、退货率）。
 *
 * 两种状态跟的东西也不一样：
 *  - 未合作：开发过程记录（怎么找到的、卡在哪、下一步怎么推）；
 *  - 已合作：合作情况跟进（本月出货、异常、满意度、续约）。
 *
 * 依赖 core.js（CRM.ui / CRM.store.meta）。由 customers.js 与详情页复用。
 */
(function () {
  const CRM = (window.CRM = window.CRM || {});
  const ui = () => CRM.ui;
  const esc = (v) => ui().esc(v);
  const DASH = '<span class="muted">—</span>';

  function meta() {
    return (CRM.store && CRM.store.meta) || {};
  }

  function fields(type) {
    const table = meta().profile_fields || {};
    return table[type] || table['直客'] || [];
  }

  function typeHint(type) {
    return (meta().type_hints || {})[type] || '';
  }

  function profileHint(type) {
    return (meta().profile_hints || {})[type] || '';
  }

  /* 自定义描述项：{key, label, limit, label_max, value_max} 由 meta 下发 */
  function customMeta() {
    return meta().profile_custom || { key: 'custom', label: '自定义描述', limit: 20, label_max: 20, value_max: 300 };
  }

  function customList(profile) {
    const key = customMeta().key;
    const list = (profile && profile[key]) || [];
    return Array.isArray(list)
      ? list.filter((it) => it && String(it.label || '').trim() && String(it.value || '').trim())
      : [];
  }

  /* ------------------------------------------------------------------ */
  /* 徽章                                                                */
  /* ------------------------------------------------------------------ */
  function coopBadge(status) {
    const value = status || '未合作';
    const cls = value === '已合作' ? 'badge-coop' : 'badge-dev';
    const dot = value === '已合作' ? '#10b981' : '#0ea5e9';
    return `<span class="badge ${cls}"><span class="badge-dot" style="background:${dot}"></span>${esc(value)}</span>`;
  }

  function healthBadge(health) {
    if (!health) return DASH;
    const colors = (meta().coop_health_colors) || {};
    const map = { 良好: 'badge-green', 正常: 'badge-blue', 预警: 'badge-amber', 流失风险: 'badge-red' };
    return `<span class="badge ${map[health] || 'badge-gray'}"><span class="badge-dot" style="background:${colors[health] || '#94a3b8'}"></span>${esc(health)}</span>`;
  }

  /* ------------------------------------------------------------------ */
  /* 画像取值展示                                                        */
  /* ------------------------------------------------------------------ */
  function valueText(field, value) {
    if (value == null || value === '' || (Array.isArray(value) && !value.length)) return '';
    if (field.type === 'multi') {
      const list = Array.isArray(value) ? value : String(value).split(',');
      return list
        .filter(Boolean)
        .map((v) => `<span class="pf-chip">${esc(v)}</span>`)
        .join('');
    }
    return esc(value);
  }

  function filledCount(profile) {
    const list = fields(profile && profile.__type);
    return list.filter((f) => {
      const v = profile && profile[f.key];
      return Array.isArray(v) ? v.length > 0 : Boolean(v && String(v).trim());
    }).length;
  }

  /* 画像卡：直客 / 同行渲染不同的字段组，核心字段下方跟进自定义描述项 */
  function profileCard(customer, canEdit) {
    const type = customer.customer_type || '直客';
    const profile = Object.assign({}, customer.profile || {}, { __type: type });
    const list = fields(type);
    const rows = list
      .map((f) => {
        const html = valueText(f, profile[f.key]);
        return `<div class="pf-item${html ? '' : ' pf-item-empty'}">
          <span class="pf-label">${esc(f.label)}</span>
          <div class="pf-value">${html || '<span class="muted">待补充</span>'}</div>
        </div>`;
      })
      .join('');
    const customs = customList(profile);
    const customRows = customs
      .map(
        (it) => `<div class="pf-item pf-item-custom">
          <span class="pf-label">${esc(it.label)}</span>
          <div class="pf-value">${esc(it.value)}</div>
        </div>`
      )
      .join('');
    const filled = filledCount(profile);
    const total = list.length;
    const ratio = total ? Math.round((filled * 100) / total) : 0;
    return `<section class="card pf-card">
      <div class="card-head">
        <div>
          <h2 class="card-title">客户画像 <span class="pf-type-tag">${esc(type)}</span></h2>
          <p class="card-subtitle muted text-sm">${esc(profileHint(type) || typeHint(type))} · 已填写 ${filled}/${total} 项（${ratio}%）${customs.length ? ` · 自定义 ${customs.length} 项` : ''}</p>
        </div>
        ${
          canEdit
            ? `<div class="card-actions"><button type="button" class="btn btn-secondary btn-sm" data-cust-detail-action="edit">${ui().icon('edit', 14)} ${filled ? '完善画像' : '补充画像'}</button></div>`
            : ''
        }
      </div>
      <div class="card-body">
        <div class="pf-progress"><span style="width:${ratio}%"></span></div>
        <div class="pf-grid ${type === '同行' ? 'pf-grid-peer' : 'pf-grid-direct'}">${rows}</div>
        ${
          customs.length
            ? `<div class="pf-custom-block">
                <div class="pf-custom-head"><span class="pf-custom-title">自定义描述</span><span class="muted text-sm">${customs.length} 项</span></div>
                <div class="pf-grid pf-grid-custom">${customRows}</div>
              </div>`
            : canEdit
              ? `<div class="pf-custom-empty">${ui().icon('plus', 14)}<span>还有要记的？点右上角「编辑」，可自行添加自定义描述项（如：旺季月份、退货率、特殊单证要求）。</span></div>`
              : ''
        }
        ${
          filled < total
            ? `<div class="pf-tip">${ui().icon('info', 15)}<span>画像填得越完整，报价、跟进话术与交接越顺。${type === '直客' ? '直客重点补齐主做平台、出货量与决策人描述。' : '同行重点补齐主做线路、月出货量与风险点。'}</span></div>`
            : ''
        }
      </div>
    </section>`;
  }

  /* ------------------------------------------------------------------ */
  /* 开发过程 / 合作情况 记录                                             */
  /* ------------------------------------------------------------------ */
  function kindOf(customer) {
    return (customer && customer.cooperation_status) === '已合作' ? '合作' : '开发';
  }

  function recordItem(rec, kind) {
    const extras = [];
    if (kind === '开发') {
      if (rec.feedback) extras.push(['客户反馈', esc(rec.feedback)]);
      if (rec.result) extras.push(['开发结果', esc(rec.result)]);
      if (rec.objection) extras.push(['卡点 / 异议', esc(rec.objection)]);
      if (rec.next_plan) extras.push(['下一步计划', esc(rec.next_plan)]);
    } else {
      if (rec.result) extras.push(['合作情况', esc(rec.result)]);
      if (rec.objection) extras.push(['异常 / 问题', esc(rec.objection)]);
      if (rec.feedback) extras.push(['客户反馈', esc(rec.feedback)]);
      if (rec.next_plan) extras.push(['下一步', esc(rec.next_plan)]);
    }
    if (rec.next_follow_at) extras.push(['下次跟进', esc(ui().formatDateTime(rec.next_follow_at))]);
    return `<article class="pf-record">
      <div class="pf-record-rail"><span class="pf-record-dot"></span></div>
      <div class="pf-record-body">
        <header class="pf-record-head">
          <div class="pf-record-who">
            <span class="badge badge-gray pf-method">${esc(rec.method || '其他')}</span>
            <span class="pf-record-user">${esc(rec.user_name || '—')}</span>
          </div>
          <time class="pf-record-time" title="${esc(ui().formatDateTime(rec.follow_time))}">${esc(ui().formatDateTime(rec.follow_time))}<span class="muted"> · ${esc(ui().formatRelative(rec.follow_time) || '')}</span></time>
        </header>
        <div class="pf-record-content">${esc(rec.content || '')}</div>
        ${
          extras.length
            ? `<div class="pf-record-extra">${extras
                .map((x) => `<div class="pf-record-field"><span class="pf-label">${esc(x[0])}</span><div>${x[1]}</div></div>`)
                .join('')}</div>`
            : ''
        }
      </div>
    </article>`;
  }

  function recordsCard(detail, canEdit, overrideKind) {
    const customer = detail.customer || {};
    const kind = overrideKind || kindOf(customer);
    const override = !!overrideKind;
    const list = (detail.followups || []).filter((r) => (r.kind || '开发') === kind);
    const summary = detail.record_summary || {};
    const isDev = kind === '开发';
    const title = isDev ? '开发过程记录' : '合作情况跟进';
    const subtitle = isDev
      ? '从线索到首单的全过程：怎么找到的、客户卡在哪、下一步怎么推'
      : '已合作客户的经营情况：出货是否正常、有无异常、是否需要续约或扩量';
    const count = isDev ? summary.dev_count : summary.coop_count;
    const objections = list.filter((r) => r.objection).length;
    return `<section class="card pf-card"${override ? '' : ' id="pf-records-card"'}>
      <div class="card-head">
        <div>
          <h2 class="card-title">${title} <span class="pf-count">${ui().formatNumber(count || list.length)}</span></h2>
          <p class="card-subtitle muted text-sm">${subtitle}${objections ? ` · 累计 ${objections} 条卡点/异常` : ''}</p>
        </div>
        ${
          canEdit && !override
            ? `<div class="card-actions"><button type="button" class="btn btn-secondary btn-sm" data-cust-detail-action="add-record">${ui().icon('plus', 14)} 新增${isDev ? '开发记录' : '合作跟进'}</button></div>`
            : ''
        }
      </div>
      <div class="card-body pf-record-list">
        ${
          list.length
            ? list.map((r) => recordItem(r, kind)).join('')
            : `<div class="pf-empty">${ui().icon(isDev ? 'target' : 'checkCircle', 22)}<p class="muted">还没有${isDev ? '开发过程' : '合作'}记录，点击右上角记录${isDev ? '第一次触达' : '本月合作情况'}。</p></div>`
        }
      </div>
    </section>`;
  }

  /* ------------------------------------------------------------------ */
  /* 表单：画像区块                                                      */
  /* ------------------------------------------------------------------ */
  function fieldHtml(field, value) {
    const id = 'pf-f-' + field.key;
    const v = value == null ? '' : value;
    if (field.type === 'multi') {
      const picked = (Array.isArray(v) ? v : String(v || '').split(',')).filter(Boolean).map(String);
      return `<div class="form-field full">
        <label class="form-label">${esc(field.label)}</label>
        <div class="pf-chips">${(field.options || [])
          .map(
            (opt) => `<label class="pf-check${picked.indexOf(opt) >= 0 ? ' on' : ''}">
              <input type="checkbox" data-pf-key="${esc(field.key)}" value="${esc(opt)}"${picked.indexOf(opt) >= 0 ? ' checked' : ''}>
              <span>${esc(opt)}</span>
            </label>`
          )
          .join('')}</div>
      </div>`;
    }
    if (field.type === 'select') {
      const opts = (field.options || [])
        .map((opt) => `<option value="${esc(opt)}"${String(v) === String(opt) ? ' selected' : ''}>${esc(opt)}</option>`)
        .join('');
      return `<div class="form-field">
        <label class="form-label" for="${id}">${esc(field.label)}</label>
        <select class="select" id="${id}" name="pf_${esc(field.key)}" data-pf-key="${esc(field.key)}">
          <option value="">未填写</option>${opts}
        </select>
      </div>`;
    }
    if (field.type === 'textarea') {
      return `<div class="form-field full">
        <label class="form-label" for="${id}">${esc(field.label)}</label>
        <textarea class="textarea" id="${id}" name="pf_${esc(field.key)}" data-pf-key="${esc(field.key)}" rows="2" maxlength="300" placeholder="${esc(field.placeholder || '')}">${esc(v)}</textarea>
      </div>`;
    }
    return `<div class="form-field">
      <label class="form-label" for="${id}">${esc(field.label)}</label>
      <input class="input" id="${id}" name="pf_${esc(field.key)}" data-pf-key="${esc(field.key)}" maxlength="300" placeholder="${esc(field.placeholder || '')}" value="${esc(v)}">
    </div>`;
  }

  /* 自定义描述行：一项 = 描述名 + 内容，前端可增删，服务端二次校验 */
  function customRowHtml(item) {
    const cm = customMeta();
    const label = item && item.label ? item.label : '';
    const value = item && item.value ? item.value : '';
    return `<div class="pf-custom-row" data-pf-custom-row>
      <input class="input pf-custom-label" maxlength="${cm.label_max}" placeholder="描述项，如：旺季月份" value="${esc(label)}">
      <textarea class="textarea pf-custom-value" rows="2" maxlength="${cm.value_max}" placeholder="内容，如：9-11 月货量翻倍">${esc(value)}</textarea>
      <button type="button" class="icon-btn pf-custom-del" data-pf-custom-del title="删除这一项">${ui().icon('trash', 14)}</button>
    </div>`;
  }

  function customEditorHtml(profile) {
    const cm = customMeta();
    const customs = customList(profile);
    return `<div class="pf-form-head full">
        <span class="pf-form-title">${esc(cm.label)}</span>
        <span class="pf-form-hint">核心字段没覆盖到的信息，自己加一项记着（最多 ${cm.limit} 项，描述项 ${cm.label_max} 字以内）</span>
      </div>
      <div class="pf-custom-editor full" data-pf-custom-editor>
        ${customs.map((it) => customRowHtml(it)).join('')}
      </div>
      <div class="full pf-custom-actions">
        <button type="button" class="btn btn-secondary btn-sm" data-pf-custom-add>${ui().icon('plus', 14)} 添加描述项</button>
        <span class="pf-custom-count muted text-sm">${customs.length} / ${cm.limit}</span>
      </div>`;
  }

  /** 表单里的画像区块：按当前客户性质渲染，切换性质时整体替换 */
  function formSection(type, profile) {
    const list = fields(type);
    return `<div class="pf-form-section" data-pf-section="${esc(type)}">
      <div class="pf-form-head full">
        <span class="pf-form-title">客户画像 · ${esc(type)}</span>
        <span class="pf-form-hint">${esc(profileHint(type))}（选填，可随时补充）</span>
      </div>
      ${list.map((f) => fieldHtml(f, (profile || {})[f.key])).join('')}
      ${customEditorHtml(profile)}
    </div>`;
  }

  /** 自定义描述的增删：委托绑定，scope 内重复挂载不会重复触发 */
  function bindCustomEditor(scope) {
    if (!scope || scope.dataset.pfCustomBound === '1') return;
    scope.dataset.pfCustomBound = '1';
    scope.addEventListener('click', (ev) => {
      if (ev.__pfCustomHandled) return;
      const addBtn = ev.target.closest('[data-pf-custom-add]');
      const delBtn = ev.target.closest('[data-pf-custom-del]');
      if (!addBtn && !delBtn) return;
      ev.__pfCustomHandled = true;
      const cm = customMeta();
      const wrap = scope.querySelector('[data-pf-custom-editor]');
      if (!wrap) return;
      if (addBtn) {
        const current = wrap.querySelectorAll('[data-pf-custom-row]').length;
        if (current >= cm.limit) {
          ui().toast(`自定义描述最多 ${cm.limit} 项`, 'warning');
          return;
        }
        wrap.insertAdjacentHTML('beforeend', customRowHtml(null));
        const rows = wrap.querySelectorAll('[data-pf-custom-row]');
        const last = rows[rows.length - 1];
        if (last) {
          const input = last.querySelector('.pf-custom-label');
          if (input) input.focus();
        }
      } else if (delBtn) {
        const row = delBtn.closest('[data-pf-custom-row]');
        if (row) row.remove();
      }
      const counter = scope.querySelector('.pf-custom-count');
      if (counter) counter.textContent = `${wrap.querySelectorAll('[data-pf-custom-row]').length} / ${cm.limit}`;
    });
  }

  function bindChips(scope) {
    if (!scope) return;
    scope.querySelectorAll('.pf-check input[type="checkbox"]').forEach((box) => {
      box.addEventListener('change', () => {
        const label = box.closest('.pf-check');
        if (label) label.classList.toggle('on', box.checked);
      });
    });
    bindCustomEditor(scope);
  }

  /** 读取画像表单值，只收集当前性质对应的字段，外加自定义描述项 */
  function read(scope, type) {
    const out = {};
    if (!scope) return out;
    fields(type).forEach((f) => {
      if (f.type === 'multi') {
        const picked = [];
        scope.querySelectorAll(`input[data-pf-key="${f.key}"]:checked`).forEach((box) => picked.push(box.value));
        if (picked.length) out[f.key] = picked;
        return;
      }
      const el = scope.querySelector(`[data-pf-key="${f.key}"]`);
      if (!el) return;
      const value = (el.value || '').trim();
      if (value) out[f.key] = value;
    });
    const custom = [];
    scope.querySelectorAll('[data-pf-custom-row]').forEach((row) => {
      const label = ((row.querySelector('.pf-custom-label') || {}).value || '').trim();
      const value = ((row.querySelector('.pf-custom-value') || {}).value || '').trim();
      if (!label && !value) return;
      custom.push({ label: label, value: value });
    });
    /* 始终回传 custom（哪怕是空数组），否则「删掉全部自定义项」会被旧值覆盖 */
    out[customMeta().key] = custom;
    return out;
  }

  /* ------------------------------------------------------------------ */
  /* 记录弹窗：开发过程 / 合作情况                                         */
  /* ------------------------------------------------------------------ */
  function openRecordModal(customer, onDone) {
    const kind = kindOf(customer);
    const isDev = kind === '开发';
    const methods = meta().follow_methods || ['电话', '微信', '邮件', '陌拜', '拜访', '展会', '面谈', '其他'];
    const results = isDev ? meta().dev_results || [] : meta().coop_results || [];
    const stages = (meta().stages || []).filter((s) => (meta().stage_group || {})[s] === (isDev ? '未合作' : '已合作'));
    const stageOptions = stages
      .map((s) => `<option value="${esc(s)}"${s === customer.stage ? ' selected' : ''}>${esc(s)}</option>`)
      .join('');
    const resultOptions = results.map((r) => `<option value="${esc(r)}"></option>`).join('');
    const nowValue = CRM.ui.toLocalInput(new Date());
    let modal = null;
    const body = `<form id="pf-record-form" class="cust-form" novalidate>
      <div class="pf-modal-head">
        <div>${coopBadge(customer.cooperation_status)} <span class="pf-modal-title">${isDev ? '开发过程记录' : '合作情况跟进'}</span></div>
        <p class="muted text-sm">${esc(customer.company_name)} · ${esc(customer.code || '')}</p>
      </div>
      <div class="form-grid">
        <div class="form-field">
          <label class="form-label" for="pf-rec-time">${isDev ? '触达时间' : '跟进时间'} <span class="req">*</span></label>
          <input class="input" id="pf-rec-time" type="datetime-local" name="follow_time" value="${esc(nowValue)}">
          <div class="form-error" data-error-for="follow_time"></div>
        </div>
        <div class="form-field">
          <label class="form-label" for="pf-rec-method">${isDev ? '开发方式' : '跟进方式'}</label>
          <select class="select" id="pf-rec-method" name="method">
            ${methods.map((m) => `<option value="${esc(m)}">${esc(m)}</option>`).join('')}
          </select>
        </div>
        <div class="form-field full">
          <label class="form-label" for="pf-rec-content">${isDev ? '本次开发动作' : '本次沟通内容'} <span class="req">*</span></label>
          <textarea class="textarea" id="pf-rec-content" name="content" rows="3" maxlength="5000"
            placeholder="${isDev ? '例如：电话找到物流经理，介绍美线整柜资源，对方愿意接收报价' : '例如：核对本月出货与到港情况，客户反馈派送有延误'}"></textarea>
          <div class="form-error" data-error-for="content"></div>
        </div>
        <div class="form-field">
          <label class="form-label" for="pf-rec-result">${isDev ? '开发结果' : '合作情况'}</label>
          <input class="input" id="pf-rec-result" name="result" maxlength="1000" list="pf-rec-results"
            placeholder="${isDev ? '未接通 / 已接通待跟进 / 已报价待回复…' : '正常出货 / 货量提升 / 出现异常…'}">
          <datalist id="pf-rec-results">${resultOptions}</datalist>
        </div>
        <div class="form-field">
          <label class="form-label" for="pf-rec-next-follow">下次跟进时间</label>
          <input class="input" id="pf-rec-next-follow" type="datetime-local" name="next_follow_at" value="${esc(CRM.ui.toLocalInput(customer.next_follow_at))}">
        </div>
        <div class="form-field full">
          <label class="form-label" for="pf-rec-feedback">客户反馈</label>
          <textarea class="textarea" id="pf-rec-feedback" name="feedback" rows="2" maxlength="5000"
            placeholder="${isDev ? '客户的态度、顾虑、关注点' : '客户对时效、价格、服务的评价'}"></textarea>
        </div>
        <div class="form-field full">
          <label class="form-label" for="pf-rec-objection">${isDev ? '卡点 / 异议' : '异常 / 问题'}</label>
          <textarea class="textarea" id="pf-rec-objection" name="objection" rows="2" maxlength="2000"
            placeholder="${isDev ? '例如：嫌报价高 40 美元/柜；账期只接受 30 天' : '例如：目的港派送预约被取消一次；对账单有费用争议'}"></textarea>
        </div>
        <div class="form-field full">
          <label class="form-label" for="pf-rec-next-plan">${isDev ? '下一步计划' : '下一步动作'}</label>
          <textarea class="textarea" id="pf-rec-next-plan" name="next_plan" rows="2" maxlength="2000"
            placeholder="${isDev ? '下一次要推进什么，用什么方式' : '需要协调的资源、要回访的事项'}"></textarea>
        </div>
        <div class="form-field">
          <label class="form-label" for="pf-rec-stage">${isDev ? '更新开发阶段（可选）' : '更新合作阶段（可选）'}</label>
          <select class="select" id="pf-rec-stage" name="stage">${stageOptions.replace('<option', '<option value="" selected>不改变阶段</option><option')}</select>
        </div>
        <div class="form-field">
          <label class="form-label">当前阶段</label>
          <div class="input cust-readonly">${ui().stageBadge(customer.stage)}</div>
        </div>
        <div class="form-field full">
          <div class="cust-note cust-note-info">
            ${ui().icon('info', 16)}
            <span>保存后客户「最近跟进时间」自动更新；填写下次跟进时间会同步客户提醒。${isDev ? '阶段推进到「试单中」及之后，客户会自动转为已合作。' : ''}</span>
          </div>
        </div>
        <div class="form-error cust-form-global" id="pf-rec-global" hidden></div>
      </div>
    </form>`;

    modal = CRM.ui.modal({
      title: isDev ? '记录开发过程' : '记录合作情况',
      subtitle: `${customer.company_name} · ${isDev ? '未合作' : '已合作'}`,
      size: 'lg',
      body: body,
      footer: `<button type="button" class="btn btn-secondary" id="pf-rec-cancel">取消</button>
               <button type="button" class="btn btn-primary" id="pf-rec-save">${ui().icon('plus', 15)} 保存记录</button>`,
      onMount(root) {
        /* core.js 在 onMount 前已挂载内容，直接绑定；延迟绑定会让「打开即点保存」失效 */
        {
          const form = root.querySelector('#pf-record-form');
          const saveBtn = root.querySelector('#pf-rec-save');
          const cancelBtn = root.querySelector('#pf-rec-cancel');
          const globalError = root.querySelector('#pf-rec-global');
          const contentEl = root.querySelector('#pf-rec-content');
          if (cancelBtn) cancelBtn.onclick = () => modal.close();
          if (!form || !saveBtn) return;
          saveBtn.onclick = () => form.requestSubmit();
          form.addEventListener('submit', async (ev) => {
            ev.preventDefault();
            if (saveBtn.disabled) return;
            const values = {};
            new FormData(form).forEach((v, k) => {
              values[k] = typeof v === 'string' ? v.trim() : v;
            });
            const errEl = form.querySelector('[data-error-for="content"]');
            if (errEl) errEl.textContent = '';
            if (!values.content) {
              if (errEl) errEl.textContent = isDev ? '请填写本次开发动作' : '请填写本次沟通内容';
              if (contentEl) contentEl.focus();
              return;
            }
            if (globalError) {
              globalError.hidden = true;
              globalError.textContent = '';
            }
            const payload = {
              kind: kind,
              follow_time: values.follow_time || '',
              method: values.method || '电话',
              content: values.content,
              feedback: values.feedback || '',
              result: values.result || '',
              objection: values.objection || '',
              next_plan: values.next_plan || '',
              next_follow_at: values.next_follow_at || ''
            };
            if (values.stage && values.stage !== customer.stage) payload.stage = values.stage;
            saveBtn.disabled = true;
            saveBtn.textContent = '保存中…';
            try {
              const res = await CRM.api.post('/api/customers/' + customer.id + '/followups', payload);
              let msg = (res && res.message) || '记录已保存';
              if (res && res.stage_changed) msg += '，阶段已同步更新';
              CRM.ui.toast(msg);
              modal.close();
              if (onDone) onDone(res || {});
            } catch (err) {
              if (globalError) {
                globalError.hidden = false;
                globalError.textContent = (err && err.message) || '保存失败，请稍后重试';
              }
              saveBtn.disabled = false;
              saveBtn.innerHTML = ui().icon('plus', 15) + ' 保存记录';
            }
          });
        }
      }
    });
  }

  CRM.profile = {
    fields,
    typeHint,
    coopBadge,
    healthBadge,
    profileCard,
    recordsCard,
    formSection,
    bindChips,
    read,
    openRecordModal,
    kindOf
  };
})();
