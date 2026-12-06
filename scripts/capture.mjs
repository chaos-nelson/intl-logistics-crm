#!/usr/bin/env node
/* Headless Chrome screenshot + console-error harness for the CRM.
 * Usage:
 *   node scripts/capture.mjs --user admin --pass 'Admin@123' --out /tmp/crm-shots
 * Requires Chrome at /Applications/Google Chrome.app/Contents/MacOS/Google Chrome.
 */
import { spawn } from 'node:child_process';
import { mkdirSync, writeFileSync, rmSync } from 'node:fs';
import { setTimeout as sleep } from 'node:timers/promises';

const args = Object.fromEntries(process.argv.slice(2).reduce((acc, cur, i, arr) => {
  if (cur.startsWith('--')) acc.push([cur.slice(2), arr[i + 1] !== undefined && !arr[i + 1].startsWith('--') ? arr[i + 1] : 'true']);
  return acc;
}, []));
const BASE = args.base || 'http://127.0.0.1:8000';
const USER = args.user || 'admin';
const PASS = args.pass || 'Admin@123';
const OUT = args.out || '/tmp/crm-shots';
const PORT = Number(args.port || 9333);
const CHROME = args.chrome || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
const ROUTES = (args.routes || 'dashboard,customers,customers/31,followups,tasks,team,reports,settings').split(',');
const profile = `/tmp/crm-chrome-${PORT}`;
try { rmSync(profile, { recursive: true, force: true }); } catch {}
mkdirSync(OUT, { recursive: true });

const chrome = spawn(CHROME, [
  '--headless=new', `--remote-debugging-port=${PORT}`, `--user-data-dir=${profile}`,
  '--no-first-run', '--no-default-browser-check', '--disable-gpu', '--hide-scrollbars',
  '--window-size=1440,1000', 'about:blank'
], { stdio: 'ignore' });
let ws;
let nextId = 1;
const waiters = new Map();
const consoleErrors = [];
const pageErrors = [];

async function waitForEndpoint() {
  for (let i = 0; i < 80; i++) {
    try {
      const res = await fetch(`http://127.0.0.1:${PORT}/json/version`);
      if (res.ok) return await res.json();
    } catch {}
    await sleep(150);
  }
  throw new Error('Chrome remote debugging did not start');
}

async function connect() {
  const info = await waitForEndpoint();
  const tabs = await (await fetch(`http://127.0.0.1:${PORT}/json/list`)).json();
  const tab = tabs.find((t) => t.type === 'page') || tabs[0];
  ws = new WebSocket(tab.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => { ws.onopen = resolve; ws.onerror = reject; });
  ws.onmessage = (event) => {
    const msg = JSON.parse(event.data);
    if (msg.id && waiters.has(msg.id)) {
      const { resolve, reject } = waiters.get(msg.id);
      waiters.delete(msg.id);
      if (msg.error) reject(new Error(JSON.stringify(msg.error)));
      else resolve(msg.result);
    } else if (msg.method === 'Runtime.consoleAPICalled') {
      if (msg.params.type === 'error') consoleErrors.push((msg.params.args || []).map((a) => a.value || a.description || '').join(' '));
    } else if (msg.method === 'Runtime.exceptionThrown') {
      pageErrors.push(msg.params.exceptionDetails?.exception?.description || msg.params.exceptionDetails?.text || 'exception');
    }
  };
}

function send(method, params = {}) {
  const id = nextId++;
  return new Promise((resolve, reject) => {
    waiters.set(id, { resolve, reject });
    ws.send(JSON.stringify({ id, method, params }));
    setTimeout(() => {
      if (waiters.has(id)) { waiters.delete(id); reject(new Error('CDP timeout: ' + method)); }
    }, 30000);
  });
}

async function evaluate(expression, awaitPromise = false) {
  const res = await send('Runtime.evaluate', { expression, awaitPromise, returnByValue: true, userGesture: true });
  if (res.exceptionDetails) throw new Error(res.exceptionDetails.text || 'evaluate failed');
  return res.result?.value;
}

async function waitFor(fn, timeout = 15000) {
  const start = Date.now();
  while (Date.now() - start < timeout) {
    try {
      if (await fn()) return true;
    } catch {}
    await sleep(200);
  }
  return false;
}

async function screenshot(name) {
  const res = await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: true, fromSurface: true });
  const path = `${OUT}/${name}.png`;
  writeFileSync(path, Buffer.from(res.data, 'base64'));
  console.log('shot', path);
}

try {
  await connect();
  await send('Page.enable');
  await send('Runtime.enable');
  await send('Log.enable');
  await send('Network.enable');
  await send('Emulation.setDeviceMetricsOverride', { width: 1440, height: 1000, deviceScaleFactor: 1, mobile: false });
  await send('Page.navigate', { url: BASE + '/' });
  await waitFor(() => evaluate(`document.readyState === 'complete' && !!document.querySelector('#login-form, #page-view')`));
  await sleep(400);
  await screenshot('00-login');

  // Log in through the same-origin API; the browser stores the HttpOnly cookie.
  const login = await evaluate(`fetch('/api/auth/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(${JSON.stringify({ username: USER, password: PASS })})}).then(async r=>({status:r.status,body:await r.text()}))`, true);
  if (!login || login.status !== 200) throw new Error('login failed: ' + JSON.stringify(login));
  await send('Page.navigate', { url: BASE + '/#/dashboard' });
  await sleep(500);
  await send('Page.reload', { ignoreCache: true });
  await waitFor(() => evaluate(`document.querySelector('#page-view') && document.querySelector('#page-view').innerText.length > 5`), 20000);
  await sleep(900);

  for (const route of ROUTES) {
    const slug = route.replace(/[\/?=&]/g, '_');
    await evaluate(`location.hash = '#/${route}'`);
    await sleep(500);
    await waitFor(() => evaluate(`document.querySelector('#page-view') && document.querySelector('#page-view').innerText.length > 5`), 15000);
    await sleep(900);
    await screenshot(`01-${slug}`);
  }

  const metrics = await evaluate(`JSON.stringify(['#app','.sidebar','.main-area','.content','.page-view','.page','.cust-page','.cust-filter-row','.cust-filter-row select','.cust-list-card','.cust-table'].map(sel=>{const el=document.querySelector(sel);if(!el)return [sel,null];const r=el.getBoundingClientRect();const cs=getComputedStyle(el);return [sel,{x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),display:cs.display,flexWrap:cs.flexWrap,width:cs.width,position:cs.position}]}))`);
  console.log('\n--- metrics ---\n' + metrics);
  const headers = await evaluate(`JSON.stringify([...document.querySelectorAll('.cust-table thead th')].map(th=>{const r=th.getBoundingClientRect();return {t:th.innerText,x:Math.round(r.x),w:Math.round(r.width)}}).concat([{scroll:[document.querySelector('.cust-list-area')?.scrollWidth, document.querySelector('.cust-list-area')?.clientWidth]}]))`);
  console.log('\n--- customer headers ---\n' + headers);
  const bodyText = await evaluate(`document.body.innerText.slice(0,3000)`);
  console.log('\n--- page text sample ---\n' + bodyText);
  console.log('\n--- console errors ---\n' + (consoleErrors.length ? consoleErrors.join('\n') : 'none'));
  console.log('\n--- page errors ---\n' + (pageErrors.length ? pageErrors.join('\n') : 'none'));
  writeFileSync(`${OUT}/console-errors.json`, JSON.stringify({ consoleErrors, pageErrors }, null, 2));
} catch (err) {
  console.error('CAPTURE FAILED', err);
  process.exitCode = 1;
} finally {
  try { ws && ws.close(); } catch {}
  try { chrome.kill('SIGKILL'); } catch {}
  await sleep(300);
}
