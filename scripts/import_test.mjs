#!/usr/bin/env node
/* Focused Excel import UI test using CDP file upload. */
import { spawn } from 'node:child_process';
import { rmSync, mkdirSync, writeFileSync } from 'node:fs';
import { setTimeout as sleep } from 'node:timers/promises';

const BASE = 'http://127.0.0.1:8000';
const PORT = 9555;
const FILE = process.argv[2] || '/tmp/crm_ui_import.xlsx';
const OUT = '/tmp/crm-import-test';
const profile = `/tmp/crm-import-profile-${PORT}`;
try { rmSync(profile, { recursive: true, force: true }); } catch {}
mkdirSync(OUT, { recursive: true });
const chrome = spawn('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', [
  '--headless=new', `--remote-debugging-port=${PORT}`, `--user-data-dir=${profile}`,
  '--no-first-run', '--no-default-browser-check', '--disable-gpu', '--window-size=1440,1000', 'about:blank'
], { stdio: 'ignore' });
let ws, nextId = 1;
const waiters = new Map();
const errors = [];
const results = [];
const rec = (n, p, d = '') => { results.push({ n, p, d }); console.log(`${p ? 'PASS' : 'FAIL'} · ${n}${d ? ' · ' + d : ''}`); if (!p) process.exitCode = 1; };
async function connect() {
  let tabs;
  for (let i = 0; i < 80; i++) {
    try { tabs = await (await fetch(`http://127.0.0.1:${PORT}/json/list`)).json(); if (tabs.length) break; } catch {}
    await sleep(150);
  }
  const tab = tabs.find((t) => t.type === 'page') || tabs[0];
  ws = new WebSocket(tab.webSocketDebuggerUrl);
  await new Promise((res, rej) => { ws.onopen = res; ws.onerror = rej; });
  ws.onmessage = (ev) => {
    const m = JSON.parse(ev.data);
    if (m.id && waiters.has(m.id)) { const w = waiters.get(m.id); waiters.delete(m.id); m.error ? w.reject(new Error(JSON.stringify(m.error))) : w.resolve(m.result); }
    else if (m.method === 'Runtime.exceptionThrown') errors.push(m.params.exceptionDetails?.exception?.description || 'exception');
    else if (m.method === 'Runtime.consoleAPICalled' && m.params.type === 'error') errors.push((m.params.args || []).map((a) => a.value || a.description || '').join(' '));
  };
}
function send(method, params = {}) {
  const id = nextId++;
  return new Promise((res, rej) => {
    waiters.set(id, { resolve: res, reject: rej });
    ws.send(JSON.stringify({ id, method, params }));
    setTimeout(() => { if (waiters.has(id)) { waiters.delete(id); rej(new Error('timeout ' + method)); } }, 30000);
  });
}
async function ev(expression, awaitPromise = false) {
  const r = await send('Runtime.evaluate', { expression, awaitPromise, returnByValue: true, userGesture: true });
  if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description || 'eval error');
  return r.result?.value;
}
async function waitFor(expr, timeout = 20000) {
  const t = Date.now();
  while (Date.now() - t < timeout) { try { if (await ev(expr)) return true; } catch {} await sleep(200); }
  throw new Error('timeout: ' + expr);
}
async function shot(name) {
  const r = await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: true });
  writeFileSync(`${OUT}/${name}.png`, Buffer.from(r.data, 'base64'));
}
try {
  await connect();
  await send('Page.enable'); await send('Runtime.enable'); await send('DOM.enable');
  await send('Emulation.setDeviceMetricsOverride', { width: 1440, height: 1000, deviceScaleFactor: 1, mobile: false });
  await send('Page.navigate', { url: BASE + '/' });
  await waitFor(`!!document.querySelector('#login-form')`);
  const loginStatus = await ev(`fetch('/api/auth/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({username:'admin',password:'Admin@123'})}).then(r=>r.status)`, true);
  console.log('login status', loginStatus);
  await send('Page.navigate', { url: BASE + '/#/customers' });
  await sleep(1200);
  console.log('after nav', await ev(`location.href + ' :: ' + document.body.innerText.slice(0,120)`));
  await send('Page.reload', { ignoreCache: true });
  await sleep(1800);
  console.log('after reload', await ev(`location.href + ' :: ' + document.body.innerText.slice(0,120)`));
  await shot('00-debug');
  await waitFor(`document.querySelectorAll('.cust-table tbody tr').length > 0`, 25000);
  await sleep(500);
  await ev(`document.querySelector('[data-cust-action="import"]').click();true`);
  await waitFor(`!!document.querySelector('#cust-import-file')`);
  // Upload the file directly through CDP.
  const obj = await send('Runtime.evaluate', { expression: `document.querySelector('#cust-import-file')`, returnByValue: false });
  await send('DOM.setFileInputFiles', { files: [FILE], objectId: obj.result.objectId });
  await ev(`document.querySelector('#cust-import-file').dispatchEvent(new Event('change',{bubbles:true}));true`);
  await waitFor(`document.querySelector('.cust-file-meta') && document.querySelector('[data-wiz-action="next"]') && !document.querySelector('[data-wiz-action="next"]').disabled`);
  await sleep(500);
  await shot('01-file-selected');
  rec('选择 Excel 文件后进入可预览状态', true);
  await ev(`document.querySelector('[data-wiz-action="next"]').click();true`);
  await waitFor(`document.querySelector('.cust-preview-stats') && document.querySelectorAll('.cust-preview-row').length > 0`, 25000);
  await sleep(400);
  await shot('02-preview');
  const previewText = await ev(`document.querySelector('.modal').innerText`);
  rec('预览显示行级结果', previewText.includes('UI导入验收公司') && previewText.includes('公司名称不能为空') && previewText.includes('可导入'));
  rec('预览识别公司名称疑似重复', previewText.includes('Pacific Bridge Logistics') && previewText.includes('重复'));
  rec('预览识别模板内重复电话', previewText.includes('模板内'));
  // select skip and confirm
  const dupChoice = await ev(`(()=>{const r=document.querySelector('input[name="dup-action"][value="skip"]');if(!r)return false;r.click();return true})()`);
  await sleep(400);
  const confirmState = await ev(`JSON.stringify({checked:!!document.querySelector('input[name="dup-action"]:checked'),disabled:document.querySelector('#cust-import-confirm').disabled,tip:document.querySelector('#cust-import-tip')?document.querySelector('#cust-import-tip').innerText:''})`);
  console.log('dupChoice=',dupChoice,'confirmState=',confirmState);
  await waitFor(`!document.querySelector('#cust-import-confirm').disabled`);
  await ev(`document.querySelector('#cust-import-confirm').click();true`);
  await waitFor(`document.body.innerText.includes('第 3 步：导入完成')`, 25000);
  await sleep(500);
  await shot('03-result');
  const resultText = await ev(`document.querySelector('.modal').innerText`);
  rec('确认导入后展示成功/跳过/失败数量', resultText.includes('成功导入') && resultText.includes('跳过重复') && resultText.includes('失败'));
  const imported = await ev(`(async()=>{const r=await fetch('/api/customers?search='+encodeURIComponent('UI导入验收公司A'));const j=await r.json();return j.pagination.total})()`, true);
  rec('导入数据真实写入数据库', imported === 1, 'count=' + imported);
  await ev(`document.querySelector('[data-wiz-action="finish"]').click();true`);
  await sleep(800);
  rec('导入结果页关闭并回到客户列表', !(await ev(`!!document.querySelector('#cust-import-file')`)));
  rec('无前端未捕获异常', errors.length === 0, errors.join(' | '));
} catch (e) {
  console.error('IMPORT UI TEST CRASHED', e);
  process.exitCode = 1;
} finally {
  console.log('\n=== SUMMARY ===');
  console.log(JSON.stringify(results, null, 2));
  console.log('shots:', OUT);
  try { ws && ws.close(); } catch {}
  try { chrome.kill('SIGKILL'); } catch {}
  await sleep(200);
}
