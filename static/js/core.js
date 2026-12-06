/* 国际物流CRM · core.js
 * API client, lightweight UI kit, formatting helpers and page registry.
 * No external dependencies. Page modules attach themselves to CRM.pages.
 */
(function () {
  'use strict';

  const CRM = (window.CRM = window.CRM || {});
  CRM.pages = CRM.pages || {};
  CRM.store = Object.assign({ user: null, meta: null, today: '', taskBadge: 0 }, CRM.store || {});

  /* ------------------------------------------------------------------ */
  /* Constants                                                          */
  /* ------------------------------------------------------------------ */
  /* 未合作 6 阶段 + 已合作 4 阶段：颜色区分“在开发”与“在合作” */
  const STAGE_CLASS = {
    '待联系': 'badge-gray',
    '已联系': 'badge-blue',
    '需求确认': 'badge-cyan',
    '已报价': 'badge-purple',
    '暂缓开发': 'badge-slate',
    '已流失': 'badge-red',
    '试单中': 'badge-amber',
    '稳定合作': 'badge-green',
    '暂停合作': 'badge-orange',
    '已终止': 'badge-slate'
  };
  const STAGE_COLOR = {
    '待联系': '#64748b',
    '已联系': '#0ea5e9',
    '需求确认': '#6366f1',
    '已报价': '#8b5cf6',
    '暂缓开发': '#94a3b8',
    '已流失': '#ef4444',
    '试单中': '#f59e0b',
    '稳定合作': '#10b981',
    '暂停合作': '#f97316',
    '已终止': '#64748b'
  };
  /* 客户性质只有两类 */
  const TYPE_CLASS = { '直客': 'badge-cyan', '同行': 'badge-purple' };
  const ROLE_LABELS = { admin: '管理员', staff: '业务账户' };
  CRM.constants = { STAGE_CLASS, STAGE_COLOR, TYPE_CLASS, ROLE_LABELS };

  /* ------------------------------------------------------------------ */
  /* Utilities                                                          */
  /* ------------------------------------------------------------------ */
  function esc(value) {
    if (value === null || value === undefined) return '';
    return String(value)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }
  const escapeAttr = esc;

  function formatNumber(n) {
    n = Number(n || 0);
    if (!isFinite(n)) return '0';
    return n.toLocaleString('zh-CN');
  }

  function pad(n) { return String(n).padStart(2, '0'); }

  function parseDate(value) {
    if (!value) return null;
    if (value instanceof Date) return isNaN(value.getTime()) ? null : value;
    const s = String(value).trim().replace('T', ' ');
    const m = s.match(/^(\d{4})-(\d{1,2})-(\d{1,2})(?:[ ](\d{1,2}):(\d{1,2})(?::(\d{1,2}))?)?/);
    if (!m) {
      const d = new Date(value);
      return isNaN(d.getTime()) ? null : d;
    }
    return new Date(+m[1], +m[2] - 1, +m[3], +(m[4] || 0), +(m[5] || 0), +(m[6] || 0));
  }

  function formatDate(value) {
    const d = parseDate(value);
    if (!d) return '—';
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  }

  function formatDateTime(value, withSeconds) {
    const d = parseDate(value);
    if (!d) return '—';
    return `${formatDate(d)} ${pad(d.getHours())}:${pad(d.getMinutes())}${withSeconds ? ':' + pad(d.getSeconds()) : ''}`;
  }

  function formatTime(value) {
    const d = parseDate(value);
    if (!d) return '—';
    return `${pad(d.getHours())}:${pad(d.getMinutes())}`;
  }

  function formatRelative(value) {
    const d = parseDate(value);
    if (!d) return '—';
    const diff = Date.now() - d.getTime();
    const mins = Math.round(diff / 60000);
    if (mins < 0) {
      const future = -mins;
      if (future < 60) return `${future} 分钟后`;
      if (future < 60 * 24) return `${Math.round(future / 60)} 小时后`;
      return `${Math.round(future / 1440)} 天后`;
    }
    if (mins < 1) return '刚刚';
    if (mins < 60) return `${mins} 分钟前`;
    if (mins < 60 * 24) return `${Math.floor(mins / 60)} 小时前`;
    if (mins < 60 * 24 * 2) return '昨天';
    if (mins < 60 * 24 * 30) return `${Math.floor(mins / 1440)} 天前`;
    return formatDate(d);
  }

  function todayStr() {
    if (CRM.store.today) return CRM.store.today;
    const d = new Date();
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  }

  function isOverdue(value) {
    if (!value) return false;
    return formatDate(value) < todayStr();
  }
  function isToday(value) {
    return !!value && formatDate(value) === todayStr();
  }
  function toLocalInput(value) {
    const d = parseDate(value);
    if (!d) return '';
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
  }
  function addDays(dateStr, days) {
    const d = parseDate(dateStr) || new Date();
    d.setDate(d.getDate() + Number(days || 0));
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  }
  function dayLabel(dateStr) {
    const t = todayStr();
    if (dateStr === t) return '今天';
    if (dateStr === addDays(t, 1)) return '明天';
    if (dateStr === addDays(t, -1)) return '昨天';
    return formatDate(dateStr);
  }

  function debounce(fn, wait) {
    let timer = null;
    return function () {
      const args = arguments;
      const ctx = this;
      clearTimeout(timer);
      timer = setTimeout(() => fn.apply(ctx, args), wait || 250);
    };
  }

  function truncate(text, len) {
    text = String(text || '');
    len = len || 48;
    return text.length > len ? text.slice(0, len) + '…' : text;
  }

  function initials(name) {
    name = String(name || '').trim();
    if (!name) return '?';
    if (/^[\u4e00-\u9fa5]/.test(name)) return name.slice(-2);
    const parts = name.split(/\s+/).filter(Boolean);
    if (parts.length >= 2) return (parts[0][0] + parts[1][0]).toUpperCase();
    return name.slice(0, 2).toUpperCase();
  }

  const AVATAR_COLORS = ['#2563eb', '#0f9f8f', '#7c3aed', '#d97706', '#db2777', '#0891b2', '#4f46e5', '#059669', '#dc2626', '#475569'];
  function avatarColor(name) {
    let hash = 0;
    const s = String(name || '');
    for (let i = 0; i < s.length; i++) hash = (hash * 31 + s.charCodeAt(i)) >>> 0;
    return AVATAR_COLORS[hash % AVATAR_COLORS.length];
  }
  function avatar(name, size) {
    size = size || 36;
    const color = avatarColor(name);
    const fs = Math.max(10, Math.round(size * 0.36));
    return `<span class="avatar" title="${escapeAttr(name)}" style="width:${size}px;height:${size}px;font-size:${fs}px;background:${color}">${esc(initials(name))}</span>`;
  }

  /* ------------------------------------------------------------------ */
  /* Icons                                                              */
  /* ------------------------------------------------------------------ */
  const ICONS = {
    dashboard: '<rect x="3" y="3" width="7" height="9" rx="1.5"/><rect x="14" y="3" width="7" height="5" rx="1.5"/><rect x="14" y="12" width="7" height="9" rx="1.5"/><rect x="3" y="16" width="7" height="5" rx="1.5"/>',
    customers: '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/>',
    followup: '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/><path d="M8 9h8M8 13h5"/>',
    team: '<path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M23 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/>',
    chart: '<path d="M3 3v18h18"/><path d="M7 16v-5M12 16V7M17 16v-8"/>',
    settings: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/>',
    search: '<circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    filter: '<path d="M22 3H2l8 9.46V19l4 2v-8.54z"/>',
    download: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="M7 10l5 5 5-5"/><path d="M12 15V3"/>',
    upload: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="M17 8l-5-5-5 5"/><path d="M12 3v12"/>',
    edit: '<path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/><path d="M18.5 2.5a2.12 2.12 0 0 1 3 3L12 15l-4 1 1-4z"/>',
    trash: '<path d="M3 6h18M8 6V4a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1v2"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/><path d="M10 11v6M14 11v6"/>',
    transfer: '<path d="M17 3l4 4-4 4"/><path d="M21 7H9a4 4 0 0 0-4 4v1"/><path d="M7 21l-4-4 4-4"/><path d="M3 17h12a4 4 0 0 0 4-4v-1"/>',
    phone: '<path d="M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6A19.79 19.79 0 0 1 2.12 4.18 2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72c.12.89.34 1.76.65 2.59a2 2 0 0 1-.45 2.11L8.09 9.91a16 16 0 0 0 6 6l1.49-1.22a2 2 0 0 1 2.11-.45c.83.31 1.7.53 2.59.65A2 2 0 0 1 22 16.92z"/>',
    mail: '<rect x="2" y="4" width="20" height="16" rx="2"/><path d="m22 6-10 7L2 6"/>',
    chat: '<path d="M21 11.5a8.38 8.38 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.38 8.38 0 0 1-3.8-.9L3 21l1.9-5.7a8.38 8.38 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.38 8.38 0 0 1 3.8-.9h.5a8.48 8.48 0 0 1 8 8z"/>',
    calendar: '<rect x="3" y="4" width="18" height="18" rx="2"/><path d="M16 2v4M8 2v4M3 10h18"/>',
    clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    check: '<path d="M20 6 9 17l-5-5"/>',
    checkCircle: '<circle cx="12" cy="12" r="9"/><path d="m8.5 12.5 2.5 2.5 4.5-5"/>',
    x: '<path d="M18 6 6 18M6 6l12 12"/>',
    xCircle: '<circle cx="12" cy="12" r="9"/><path d="m15 9-6 6M9 9l6 6"/>',
    alert: '<path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/><path d="M12 9v4M12 17h.01"/>',
    alertCircle: '<circle cx="12" cy="12" r="9"/><path d="M12 8v4M12 16h.01"/>',
    chevronDown: '<path d="m6 9 6 6 6-6"/>',
    chevronRight: '<path d="m9 18 6-6-6-6"/>',
    chevronLeft: '<path d="m15 18-6-6 6-6"/>',
    more: '<circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/><circle cx="5" cy="12" r="1"/>',
    logout: '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><path d="m16 17 5-5-5-5"/><path d="M21 12H9"/>',
    lock: '<rect x="3" y="11" width="18" height="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/>',
    eye: '<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7-10-7-10-7z"/><circle cx="12" cy="12" r="3"/>',
    eyeOff: '<path d="M9.88 9.88a3 3 0 1 0 4.24 4.24"/><path d="M10.73 5.08A10.43 10.43 0 0 1 12 5c6.5 0 10 7 10 7a13.16 13.16 0 0 1-1.67 2.68"/><path d="M6.61 6.61A13.53 13.53 0 0 0 2 12s3.5 7 10 7a9.74 9.74 0 0 0 5.39-1.61"/><path d="m2 2 20 20"/>',
    arrowLeft: '<path d="M19 12H5M12 19l-7-7 7-7"/>',
    arrowRight: '<path d="M5 12h14M12 5l7 7-7 7"/>',
    bell: '<path d="M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.7 21a2 2 0 0 1-3.4 0"/>',
    refresh: '<path d="M21 2v6h-6"/><path d="M3 12a9 9 0 0 1 15-6.7L21 8"/><path d="M3 22v-6h6"/><path d="M21 12a9 9 0 0 1-15 6.7L3 16"/>',
    menu: '<path d="M3 6h18M3 12h18M3 18h18"/>',
    file: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6"/><path d="M8 13h8M8 17h5"/>',
    excel: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6"/><path d="m9 13 6 6M15 13l-6 6"/>',
    user: '<path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/>',
    key: '<circle cx="7.5" cy="15.5" r="5.5"/><path d="m21 2-9.6 9.6"/><path d="m15.5 7.5 3 3L22 7l-3-3"/>',
    shield: '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><path d="m9 12 2 2 4-4"/>',
    layers: '<path d="m12 2 9 5-9 5-9-5z"/><path d="m3 12 9 5 9-5"/><path d="m3 17 9 5 9-5"/>',
    globe: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a15.3 15.3 0 0 1 4 9 15.3 15.3 0 0 1-4 9 15.3 15.3 0 0 1-4-9 15.3 15.3 0 0 1 4-9z"/>',
    mapPin: '<path d="M21 10c0 7-9 13-9 13s-9-6-9-13a9 9 0 0 1 18 0z"/><circle cx="12" cy="10" r="3"/>',
    briefcase: '<rect x="2" y="7" width="20" height="14" rx="2"/><path d="M16 21V5a2 2 0 0 0-2-2h-4a2 2 0 0 0-2 2v16"/>',
    trending: '<path d="m22 7-8.5 8.5-5-5L2 17"/><path d="M16 7h6v6"/>',
    target: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1"/>',
    star: '<path d="m12 2 3.09 6.26L22 9.27l-5 4.87 1.18 6.88L12 17.77l-6.18 3.25L7 14.14 2 9.27l6.91-1.01z"/>',
    inbox: '<path d="M22 12h-6l-2 3h-4l-2-3H2"/><path d="M5.45 5.11 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11z"/>',
    external: '<path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/><path d="M15 3h6v6"/><path d="M10 14 21 3"/>',
    print: '<path d="M6 9V2h12v7"/><path d="M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2"/><rect x="6" y="14" width="12" height="8"/>',
    copy: '<rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
    plusCircle: '<circle cx="12" cy="12" r="9"/><path d="M12 8v8M8 12h8"/>',
    dot: '<circle cx="12" cy="12" r="3"/>'
  };

  function icon(name, size, cls) {
    const path = ICONS[name] || ICONS.dot;
    size = size || 18;
    return `<svg class="icon${cls ? ' ' + cls : ''}" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${path}</svg>`;
  }

  /* ------------------------------------------------------------------ */
  /* API client                                                         */
  /* ------------------------------------------------------------------ */
  class ApiError extends Error {
    constructor(message, status, code, data) {
      super(message);
      this.name = 'ApiError';
      this.status = status || 0;
      this.code = code || 'error';
      this.data = data || null;
    }
  }

  function buildUrl(path, params) {
    if (!params) return path;
    const qs = new URLSearchParams();
    Object.keys(params).forEach((key) => {
      const val = params[key];
      if (val === undefined || val === null || val === '') return;
      qs.append(key, val);
    });
    const str = qs.toString();
    if (!str) return path;
    return path + (path.includes('?') ? '&' : '?') + str;
  }

  async function parseResponse(res) {
    const text = await res.text();
    let data = null;
    if (text) {
      try { data = JSON.parse(text); } catch (e) { data = null; }
    }
    if (!res.ok) {
      const err = (data && data.error) || {};
      const apiErr = new ApiError(err.message || `请求失败（${res.status}）`, res.status, err.code, data);
      if (res.status === 401) {
        CRM.store.user = null;
        window.dispatchEvent(new CustomEvent('crm:unauthorized'));
      }
      throw apiErr;
    }
    return data === null ? {} : data;
  }

  async function request(method, path, body) {
    const opts = {
      method,
      credentials: 'same-origin',
      headers: { 'X-Requested-With': 'XMLHttpRequest', 'Accept': 'application/json' }
    };
    if (body !== undefined && body !== null) {
      opts.headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(body);
    }
    const res = await fetch(path, opts);
    return parseResponse(res);
  }

  const api = {
    get(path, params) { return request('GET', buildUrl(path, params)); },
    post(path, body) { return request('POST', path, body || {}); },
    put(path, body) { return request('PUT', path, body || {}); },
    del(path) { return request('DELETE', path); },
    async download(path, fallbackName) {
      const res = await fetch(path, { credentials: 'same-origin', headers: { 'X-Requested-With': 'XMLHttpRequest' } });
      if (!res.ok) {
        await parseResponse(res);
        return;
      }
      const blob = await res.blob();
      let filename = fallbackName || '下载文件';
      const cd = res.headers.get('Content-Disposition') || '';
      const star = cd.match(/filename\*=UTF-8''([^;]+)/i);
      if (star) {
        try { filename = decodeURIComponent(star[1]); } catch (e) {}
      } else {
        const plain = cd.match(/filename="?([^";]+)"?/i);
        if (plain) filename = plain[1];
      }
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 3000);
    },
    readFileAsBase64(file) {
      return new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onerror = () => reject(new Error('文件读取失败'));
        reader.onload = () => {
          const result = String(reader.result || '');
          const idx = result.indexOf(',');
          resolve(idx >= 0 ? result.slice(idx + 1) : result);
        };
        reader.readAsDataURL(file);
      });
    },
    async previewWorkbook(file) {
      const content_base64 = await api.readFileAsBase64(file);
      return api.post('/api/customers/import/preview', { filename: file.name, content_base64 });
    }
  };
  CRM.api = api;
  CRM.ApiError = ApiError;

  /* ------------------------------------------------------------------ */
  /* Toast                                                              */
  /* ------------------------------------------------------------------ */
  const TOAST_ICONS = { success: 'checkCircle', error: 'xCircle', warning: 'alertCircle', info: 'bell' };
  function toast(message, type, title) {
    type = type || 'success';
    let root = document.getElementById('toast-root');
    if (!root) {
      root = document.createElement('div');
      root.id = 'toast-root';
      document.body.appendChild(root);
    }
    const el = document.createElement('div');
    el.className = `toast toast-${type}`;
    el.innerHTML = `<span class="toast-icon">${icon(TOAST_ICONS[type] || 'bell', 19)}</span>
      <div class="toast-content">${title ? `<div class="toast-title">${esc(title)}</div>` : ''}<div class="toast-message">${esc(message)}</div></div>
      <button class="toast-close" type="button" aria-label="关闭">${icon('x', 14)}</button>`;
    const close = () => {
      el.classList.add('toast-out');
      setTimeout(() => el.remove(), 180);
    };
    el.querySelector('.toast-close').addEventListener('click', close);
    root.appendChild(el);
    setTimeout(close, type === 'error' ? 5200 : 3500);
  }

  function notifyError(err) {
    console.error(err);
    if (err && err.status === 401) return;
    toast((err && err.message) || '操作失败，请稍后重试', 'error');
  }

  /* ------------------------------------------------------------------ */
  /* Modal                                                              */
  /* ------------------------------------------------------------------ */
  let modalCount = 0;
  function mountNode(target, value) {
    if (!value) return null;
    if (value instanceof Node) {
      target.appendChild(value);
      return value;
    }
    target.innerHTML = String(value);
    return target;
  }

  function modal(options) {
    options = options || {};
    const root = document.getElementById('modal-root') || document.body;
    const overlay = document.createElement('div');
    overlay.className = 'modal-overlay';
    const sizeClass = options.size ? ` modal-${options.size}` : '';
    overlay.innerHTML = `<div class="modal${sizeClass}" role="dialog" aria-modal="true" aria-label="${escapeAttr(options.title || '对话框')}">
      <div class="modal-head">
        <div class="modal-heading"><h3 class="modal-title">${esc(options.title || '')}</h3>${options.subtitle ? `<p class="modal-subtitle">${esc(options.subtitle)}</p>` : ''}</div>
        <button class="modal-close" type="button" aria-label="关闭">${icon('x', 18)}</button>
      </div>
      <div class="modal-body"></div>
      ${options.footer !== null ? '<div class="modal-foot"></div>' : ''}
    </div>`;
    const modalEl = overlay.querySelector('.modal');
    const bodyEl = overlay.querySelector('.modal-body');
    const footEl = overlay.querySelector('.modal-foot');
    mountNode(bodyEl, options.body || '');
    if (footEl && options.footer !== undefined) mountNode(footEl, options.footer);
    else if (footEl) footEl.remove();

    let closed = false;
    function close() {
      if (closed) return;
      closed = true;
      overlay.classList.add('modal-overlay-out');
      document.removeEventListener('keydown', onKey);
      modalCount = Math.max(0, modalCount - 1);
      if (modalCount === 0) document.body.classList.remove('modal-open');
      setTimeout(() => overlay.remove(), 170);
    }
    function onKey(e) {
      if (e.key === 'Escape') close();
    }
    overlay.querySelector('.modal-close').addEventListener('click', close);
    if (options.closeOnBackdrop !== false) {
      overlay.addEventListener('mousedown', (e) => { if (e.target === overlay) close(); });
    }
    document.addEventListener('keydown', onKey);
    document.body.classList.add('modal-open');
    modalCount++;
    root.appendChild(overlay);
    setTimeout(() => {
      const first = modalEl.querySelector('input:not([type=hidden]), select, textarea, button.btn-primary');
      if (first) first.focus();
    }, 40);
    if (typeof options.onMount === 'function') {
      try { options.onMount(overlay, close, { body: bodyEl, footer: footEl }); } catch (e) { notifyError(e); }
    }
    return { el: overlay, modal: modalEl, body: bodyEl, footer: footEl, close };
  }

  function confirmDialog(options) {
    return new Promise((resolve) => {
      options = typeof options === 'string' ? { message: options } : (options || {});
      let settled = false;
      const done = (val) => {
        if (settled) return;
        settled = true;
        resolve(val);
      };
      const m = modal({
        title: options.title || '请确认',
        size: 'sm',
        closeOnBackdrop: options.closeOnBackdrop !== false,
        body: `<div class="confirm-body"><div class="confirm-icon ${options.danger ? 'danger' : ''}">${icon(options.danger ? 'alert' : 'alertCircle', 22)}</div><p>${esc(options.message || '确认执行此操作？')}</p>${options.detail ? `<div class="confirm-detail">${esc(options.detail)}</div>` : ''}</div>`,
        footer: `<button class="btn btn-secondary" data-confirm="0">取消</button><button class="btn ${options.danger ? 'btn-danger' : 'btn-primary'}" data-confirm="1">${esc(options.confirmText || '确认')}</button>`,
        onMount: (el, close) => {
          el.querySelectorAll('[data-confirm]').forEach((btn) => {
            btn.addEventListener('click', () => {
              done(btn.dataset.confirm === '1');
              close();
            });
          });
          el.addEventListener('click', (e) => {
            if (e.target === el) done(false);
          });
        }
      });
      const originalClose = m.close;
      m.close = () => { done(false); originalClose(); };
      m.el.querySelector('.modal-close').addEventListener('click', () => done(false));
      m.el.addEventListener('mousedown', (e) => { if (e.target === m.el) done(false); });
      document.addEventListener('keydown', function confirmEsc(e) {
        if (e.key === 'Escape') { done(false); document.removeEventListener('keydown', confirmEsc); }
      });
    });
  }

  /* ------------------------------------------------------------------ */
  /* Badges / atoms                                                     */
  /* ------------------------------------------------------------------ */
  function badge(textValue, cls) {
    return `<span class="badge ${cls || 'badge-gray'}">${esc(textValue)}</span>`;
  }
  function typeBadge(type) {
    return badge(type || '—', TYPE_CLASS[type] || 'badge-gray');
  }
  function levelBadge(level) {
    return badge(level || '普通', level === '重点' ? 'badge-amber' : 'badge-gray');
  }
  function stageBadge(stage) {
    return `<span class="badge ${STAGE_CLASS[stage] || 'badge-gray'}"><span class="badge-dot" style="background:${STAGE_COLOR[stage] || '#94a3b8'}"></span>${esc(stage || '—')}</span>`;
  }
  function taskBadge(status) {
    const cls = status === '已完成' ? 'badge-green' : status === '已取消' ? 'badge-gray' : 'badge-amber';
    return badge(status || '—', cls);
  }
  function statusDot(color) {
    return `<span class="status-dot" style="background:${color || '#94a3b8'}"></span>`;
  }

  function statCard(o) {
    o = o || {};
    const inner = `<div class="stat-icon stat-${o.color || 'blue'}">${icon(o.icon || 'chart', 22)}</div>
      <div class="stat-main"><div class="stat-value">${o.value !== undefined ? esc(o.value) : '—'}${o.unit ? `<span class="stat-unit">${esc(o.unit)}</span>` : ''}</div>
      <div class="stat-label">${esc(o.label || '')}</div></div>
      ${o.foot ? `<div class="stat-foot">${o.foot}</div>` : ''}`;
    if (o.href) return `<a class="stat-card stat-link" href="${escapeAttr(o.href)}">${inner}</a>`;
    return `<div class="stat-card">${inner}</div>`;
  }

  function pageHeader(o) {
    o = o || {};
    return `<div class="page-header">
      <div class="page-heading">
        ${o.eyebrow ? `<div class="page-eyebrow">${o.eyebrow}</div>` : ''}
        <h1 class="page-title">${o.htmlTitle || esc(o.title || '')}</h1>
        ${o.subtitle ? `<p class="page-subtitle">${esc(o.subtitle)}</p>` : ''}
      </div>
      ${o.actions ? `<div class="page-actions">${o.actions}</div>` : ''}
    </div>`;
  }

  function emptyState(o) {
    o = o || {};
    return `<div class="empty">
      <div class="empty-icon">${icon(o.icon || 'inbox', 34)}</div>
      <div class="empty-title">${esc(o.title || '暂无数据')}</div>
      ${o.description ? `<div class="empty-desc">${esc(o.description)}</div>` : ''}
      ${o.actionHtml ? `<div class="empty-action">${o.actionHtml}</div>` : ''}
    </div>`;
  }

  function skeleton(count) {
    let out = '<div class="skeleton-list">';
    for (let i = 0; i < (count || 5); i++) {
      out += '<div class="skeleton-row"><div class="skeleton skeleton-avatar"></div><div class="skeleton-lines"><div class="skeleton skeleton-line w60"></div><div class="skeleton skeleton-line w35"></div></div></div>';
    }
    return out + '</div>';
  }

  function paginationHTML(p) {
    p = p || {};
    const page = Number(p.page || 1);
    const pages = Math.max(1, Number(p.pages || 1));
    const total = Number(p.total || 0);
    const size = Number(p.page_size || 20);
    const nums = [];
    if (pages <= 7) {
      for (let i = 1; i <= pages; i++) nums.push(i);
    } else {
      nums.push(1);
      if (page > 4) nums.push('…');
      const start = Math.max(2, page - 1);
      const end = Math.min(pages - 1, page + 1);
      for (let i = start; i <= end; i++) nums.push(i);
      if (page < pages - 3) nums.push('…');
      nums.push(pages);
    }
    const btns = nums.map((n) => {
      if (n === '…') return '<span class="page-ellipsis">…</span>';
      return `<button type="button" class="page-btn${n === page ? ' active' : ''}" data-page="${n}">${n}</button>`;
    }).join('');
    return `<div class="pagination-wrap">
      <span class="pagination-info">共 ${formatNumber(total)} 条${size ? ` · 每页 ${size} 条` : ''}</span>
      <div class="pagination">
        <button type="button" class="page-btn page-prev" data-page="${page - 1}" ${page <= 1 ? 'disabled' : ''} aria-label="上一页">${icon('chevronLeft', 15)}</button>
        ${btns}
        <button type="button" class="page-btn page-next" data-page="${page + 1}" ${page >= pages ? 'disabled' : ''} aria-label="下一页">${icon('chevronRight', 15)}</button>
      </div>
    </div>`;
  }

  function bindPagination(el, callback) {
    if (!el) return;
    el.querySelectorAll('[data-page]').forEach((btn) => {
      btn.addEventListener('click', () => {
        if (btn.disabled) return;
        const page = Number(btn.dataset.page);
        if (page >= 1 && typeof callback === 'function') callback(page);
      });
    });
  }

  function tabs(items, activeKey) {
    return `<div class="tabs">${(items || []).map((item) => {
      const active = item.key === activeKey;
      const count = item.count !== undefined ? `<span class="tab-count">${esc(item.count)}</span>` : '';
      if (item.href) {
        return `<a class="tab${active ? ' active' : ''}" href="${escapeAttr(item.href)}">${item.icon ? item.icon : ''}${esc(item.label)}${count}</a>`;
      }
      return `<button type="button" class="tab${active ? ' active' : ''}" data-tab="${escapeAttr(item.key)}">${esc(item.label)}${count}</button>`;
    }).join('')}</div>`;
  }

  function formToObject(form) {
    const out = {};
    if (!form) return out;
    const els = form.querySelectorAll('input[name], select[name], textarea[name]');
    els.forEach((el) => {
      if (el.type === 'checkbox') {
        if (el.value && el.value !== 'on') {
          if (el.checked) {
            out[el.name] = out[el.name] ? [].concat(out[el.name], el.value) : [el.value];
          }
        } else {
          out[el.name] = el.checked;
        }
      } else if (el.type === 'radio') {
        if (el.checked) out[el.name] = el.value;
      } else {
        out[el.name] = el.value.trim ? el.value.trim() : el.value;
      }
    });
    return out;
  }

  function fillForm(form, data) {
    if (!form || !data) return;
    Object.keys(data).forEach((key) => {
      const el = form.querySelector(`[name="${key}"]`);
      if (!el) return;
      let value = data[key];
      if (el.type === 'checkbox') {
        el.checked = !!value;
      } else if (el.type === 'datetime-local') {
        el.value = toLocalInput(value);
      } else {
        el.value = value === null || value === undefined ? '' : value;
      }
    });
  }

  function fieldError(form, message) {
    const existing = form.querySelector('.form-alert');
    if (existing) existing.remove();
    if (!message) return;
    const div = document.createElement('div');
    div.className = 'form-alert';
    div.innerHTML = `${icon('alertCircle', 16)}<span>${esc(message)}</span>`;
    form.prepend(div);
  }

  CRM.ui = {
    esc, escapeAttr, icon, toast, notifyError, modal, confirm: confirmDialog,
    badge, typeBadge, levelBadge, stageBadge, taskBadge, statusDot,
    avatar, initials, statCard, pageHeader, emptyState, paginationHTML, bindPagination, tabs,
    skeleton, formatDate, formatDateTime, formatTime, formatRelative, formatNumber,
    todayStr, isOverdue, isToday, toLocalInput, addDays, dayLabel, parseDate,
    debounce, truncate, formToObject, fillForm, fieldError,
    STAGE_CLASS, STAGE_COLOR, AVATAR_COLORS
  };

  /* ------------------------------------------------------------------ */
  /* Router shell (app.js fills in the actual renderer)                 */
  /* ------------------------------------------------------------------ */
  CRM.router = {
    current: { name: '', params: {}, query: {} },
    go(path, replace) {
      const target = '#/' + String(path || '').replace(/^#?\/?/, '');
      if (replace) {
        history.replaceState(null, '', target);
        window.dispatchEvent(new Event('hashchange'));
      } else {
        window.location.hash = target;
      }
    },
    parse() {
      const hash = window.location.hash.replace(/^#\/?/, '');
      const [pathPart, queryPart] = hash.split('?');
      const segment = pathPart.split('/').filter(Boolean);
      const query = {};
      new URLSearchParams(queryPart || '').forEach((v, k) => { query[k] = v; });
      return { segments: segment, path: '/' + segment.join('/'), query };
    }
  };

  CRM.setTaskBadge = function (n) {
    CRM.store.taskBadge = Number(n) || 0;
    const badgeEl = document.getElementById('topbar-task-badge');
    if (badgeEl) {
      badgeEl.textContent = CRM.store.taskBadge > 99 ? '99+' : String(CRM.store.taskBadge);
      badgeEl.style.display = CRM.store.taskBadge > 0 ? 'inline-flex' : 'none';
    }
  };

  CRM.setPageTitle = function (title, subtitle) {
    const el = document.getElementById('topbar-title');
    if (el) el.textContent = title || '';
    const sub = document.getElementById('topbar-subtitle');
    if (sub) sub.textContent = subtitle || '';
    document.title = (title ? title + ' · ' : '') + '国际物流CRM';
  };
})();
