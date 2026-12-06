#!/usr/bin/env node
/* Layout probe: logs table / column geometry and any horizontally clipped cells. */
import { spawn } from 'node:child_process';
import { rmSync } from 'node:fs';
import { setTimeout as sleep } from 'node:timers/promises';

const BASE = process.env.BASE || 'http://127.0.0.1:8211';
const PATH = process.env.PATHNAME || '#/customers';
const PORT = Number(process.env.CDP_PORT || 9355);
const CHROME = process.env.CHROME || '/tmp/chrome-nosandbox.sh';
const profile = `/tmp/crm-probe-${PORT}`;
try { rmSync(profile, { recursive: true, force: true }); } catch {}

const chrome = spawn(CHROME, [
  '--headless=new', `--remote-debugging-port=${PORT}`, `--user-data-dir=${profile}`,
  '--no-first-run', '--no-default-browser-check', '--disable-gpu', '--hide-scrollbars',
  '--window-size=1440,1000', 'about:blank'
], { stdio: 'ignore' });

let ws, nextId = 1;
const waiters = new Map();
function send(method, params = {}) {
  const id = nextId++;
  return new Promise((resolve, reject) => {
    waiters.set(id, { resolve, reject });
    ws.send(JSON.stringify({ id, method, params }));
    setTimeout(() => { if (waiters.has(id)) { waiters.delete(id); reject(new Error('timeout ' + method)); } }, 20000);
  });
}
async function ev(expression) {
  const r = await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true, userGesture: true });
  if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description || 'eval error');
  return r.result?.value;
}

for (let i = 0; i < 80; i++) {
  try { if ((await fetch(`http://127.0.0.1:${PORT}/json/version`)).ok) break; } catch {}
  await sleep(150);
}
const tabs = await (await fetch(`http://127.0.0.1:${PORT}/json/list`)).json();
ws = new WebSocket((tabs.find((t) => t.type === 'page') || tabs[0]).webSocketDebuggerUrl);
await new Promise((res, rej) => { ws.onopen = res; ws.onerror = rej; });
ws.onmessage = (e) => {
  const m = JSON.parse(e.data);
  if (m.id && waiters.has(m.id)) { const w = waiters.get(m.id); waiters.delete(m.id); m.error ? w.reject(new Error(JSON.stringify(m.error))) : w.resolve(m.result); }
};
await send('Page.enable');
await send('Runtime.enable');
await send('Emulation.setDeviceMetricsOverride', { width: 1440, height: 1000, deviceScaleFactor: 1, mobile: false });
await send('Page.navigate', { url: BASE + '/' });
await sleep(1600);
await ev(`(async () => {
  const r = await fetch('/api/auth/login', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({username:'admin', password:'Admin@123'})});
  return r.status;
})()`);
await ev(`location.hash = ${JSON.stringify(PATH)}`);
await send('Page.reload', { ignoreCache: true });
await sleep(3000);

const out = await ev(`(() => {
  const wrap = document.querySelector('.cust-table-wrap') || document.querySelector('.table-wrap');
  const table = document.querySelector('.cust-table');
  const ths = table ? [...table.querySelectorAll('thead th')] : [];
  const rows = table ? [...table.querySelectorAll('tbody tr')].slice(0, 2) : [];
  const cells = rows.length ? [...rows[0].children].map((td, i) => ({
    col: ths[i] ? ths[i].textContent.trim() : '#' + i,
    w: Math.round(td.getBoundingClientRect().width),
    scrollW: td.scrollWidth,
    overflow: td.scrollWidth - Math.round(td.getBoundingClientRect().width)
  })) : [];
  const statCards = document.querySelectorAll('.cust-stats .cust-stat').length;
  return {
    wrapClient: wrap ? Math.round(wrap.clientWidth) : null,
    wrapScroll: wrap ? Math.round(wrap.scrollWidth) : null,
    tableW: table ? Math.round(table.getBoundingClientRect().width) : null,
    statCards,
    cols: ths.map((t) => t.textContent.trim()),
    cells
  };
})()`);
console.log(JSON.stringify(out, null, 2));
ws.close();
chrome.kill();
process.exit(0);
