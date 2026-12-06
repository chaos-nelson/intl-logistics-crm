#!/usr/bin/env node
/* End-to-end UI flow test via Chrome DevTools Protocol (no external deps).
 * Run: node scripts/ui_test.mjs --user admin --pass 'Admin@123'
 */
import { spawn } from 'node:child_process';
import { rmSync, mkdirSync, writeFileSync } from 'node:fs';
import { setTimeout as sleep } from 'node:timers/promises';

const args = Object.fromEntries(process.argv.slice(2).reduce((acc, cur, i, arr) => {
  if (cur.startsWith('--')) acc.push([cur.slice(2), arr[i + 1] && !arr[i + 1].startsWith('--') ? arr[i + 1] : 'true']);
  return acc;
}, []));
const BASE = args.base || 'http://127.0.0.1:8000';
const USER = args.user || 'admin';
const PASS = args.pass || 'Admin@123';
const PORT = Number(args.port || 9444);
const CHROME = args.chrome || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
const profile = `/tmp/crm-ui-profile-${PORT}`;
const outDir = args.out || '/tmp/crm-ui-test';
try { rmSync(profile, { recursive: true, force: true }); } catch {}
mkdirSync(outDir, { recursive: true });

const chrome = spawn(CHROME, [
  '--headless=new', `--remote-debugging-port=${PORT}`, `--user-data-dir=${profile}`,
  '--no-first-run', '--no-default-browser-check', '--disable-gpu', '--hide-scrollbars',
  '--window-size=1440,1000', 'about:blank'
], { stdio: 'ignore' });

let ws, nextId = 1;
const waiters = new Map();
const consoleErrors = [];
const pageErrors = [];
const results = [];
function record(name, pass, detail = '') {
  results.push({ name, pass, detail });
  console.log(`${pass ? 'PASS' : 'FAIL'} · ${name}${detail ? ' · ' + detail : ''}`);
  if (!pass) process.exitCode = 1;
}

async function waitEndpoint() {
  for (let i = 0; i < 80; i++) {
    try {
      const r = await fetch(`http://127.0.0.1:${PORT}/json/version`);
      if (r.ok) return;
    } catch {}
    await sleep(150);
  }
  throw new Error('chrome not ready');
}
async function connect() {
  await waitEndpoint();
  const tabs = await (await fetch(`http://127.0.0.1:${PORT}/json/list`)).json();
  const tab = tabs.find((t) => t.type === 'page') || tabs[0];
  ws = new WebSocket(tab.webSocketDebuggerUrl);
  await new Promise((res, rej) => { ws.onopen = res; ws.onerror = rej; });
  ws.onmessage = (ev) => {
    const msg = JSON.parse(ev.data);
    if (msg.id && waiters.has(msg.id)) {
      const { resolve, reject } = waiters.get(msg.id);
      waiters.delete(msg.id);
      msg.error ? reject(new Error(JSON.stringify(msg.error))) : resolve(msg.result);
    } else if (msg.method === 'Runtime.consoleAPICalled' && msg.params.type === 'error') {
      consoleErrors.push((msg.params.args || []).map((a) => a.value || a.description || '').join(' '));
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
    setTimeout(() => { if (waiters.has(id)) { waiters.delete(id); reject(new Error('CDP timeout ' + method)); } }, 30000);
  });
}
async function ev(expression, awaitPromise = false) {
  const r = await send('Runtime.evaluate', { expression, awaitPromise, returnByValue: true, userGesture: true });
  if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description || r.exceptionDetails.text || 'evaluate error');
  return r.result?.value;
}
async function waitFor(expression, timeout = 15000, label = 'condition') {
  const start = Date.now();
  while (Date.now() - start < timeout) {
    try { if (await ev(expression)) return true; } catch {}
    await sleep(200);
  }
  throw new Error('timeout waiting: ' + label);
}
async function shot(name) {
  const r = await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: true });
  writeFileSync(`${outDir}/${name}.png`, Buffer.from(r.data, 'base64'));
}
async function goto(route, waitExpr) {
  await ev(`location.hash = '#/${route}'`);
  await sleep(300);
  if (waitExpr) await waitFor(waitExpr, 15000, route);
  await sleep(300);
}

try {
  await connect();
  await send('Page.enable');
  await send('Runtime.enable');
  await send('Log.enable');
  await send('Emulation.setDeviceMetricsOverride', { width: 1440, height: 1000, deviceScaleFactor: 1, mobile: false });
  await send('Page.navigate', { url: BASE + '/' });
  await waitFor(`!!document.querySelector('#login-form')`, 15000, 'login form');
  await sleep(300);

  // 1. real login form
  await ev(`document.querySelector('#login-username').value=${JSON.stringify(USER)};document.querySelector('#login-password').value=${JSON.stringify(PASS)};document.querySelector('#login-form').dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));true`);
  await waitFor(`!!document.querySelector('.app-shell') && !!document.querySelector('#page-view')`, 20000, 'app shell after login');
  await sleep(800);
  record('表单登录进入工作台', (await ev(`document.querySelector('.topbar-title').innerText.includes('工作台')`)));
  const loginText = await ev(`document.body.innerText`);
  record('登录后侧边栏 6 个菜单', (await ev(`document.querySelectorAll('.nav-item').length`)) === 6);

  // 2. dashboard data
  const dash = await ev(`(async()=>{const r=await fetch('/api/dashboard');return await r.json()})()`, true);
  record('工作台统计卡数量 >= 8', (await ev(`document.querySelectorAll('.dash-stats .stat-card').length`)) >= 8);
  record('工作台阶段条数量 = 10', (await ev(`document.querySelectorAll('.dash-stage-row').length`)) === 10, String(await ev(`document.querySelectorAll('.dash-stage-row').length`)));
  record('工作台阶段分组 = 未合作/已合作', (await ev(`[...document.querySelectorAll('.dash-stage-group-label')].map(e=>e.textContent).join(',')`)) === '未合作,已合作');

  // 3. customer list + search + filter
  await goto('/customers', `document.querySelectorAll('.cust-table tbody tr').length > 2`);
  const initialRows = await ev(`document.querySelectorAll('.cust-table tbody tr').length`);
  record('客户列表加载真实数据', initialRows > 2, `rows=${initialRows}`);
  await ev(`document.querySelector('#cust-search').value='Pacific';document.querySelector('[data-cust-action="search"]').click();true`);
  await waitFor(`document.querySelector('.cust-table tbody tr') && document.body.innerText.includes('Pacific Bridge Logistics')`, 10000, 'search result');
  await sleep(400);
  record('按公司名称搜索生效', await ev(`document.querySelector('.cust-table tbody').innerText.includes('Pacific Bridge Logistics')`));
  await ev(`document.querySelector('[data-cust-action="reset"]').click();true`);
  await waitFor(`document.querySelectorAll('.cust-table tbody tr').length > 2`, 10000, 'reset list');

  // 4. create customer via modal
  const unique = 'UI自动化测试客户' + Date.now().toString().slice(-6);
  await ev(`document.querySelector('.page-actions [data-cust-action="new"], [data-cust-action="new"]').click();true`);
  await waitFor(`!!document.querySelector('#cust-form')`, 10000, 'customer form');
  await shot('customer-form');
  await ev(`(()=>{const f=document.querySelector('#cust-form');f.querySelector('[name=company_name]').value=${JSON.stringify(unique)};f.querySelector('[name=customer_type]').value='直客';f.querySelector('[name=contact_name]').value='UI 测试联系人';f.querySelector('[name=phone]').value='+1 555-010-9999';f.querySelector('[name=email]').value='ui-test@example.com';f.querySelector('[name=city]').value='Los Angeles';
  const st=f.querySelector('[name=cooperation_status]');st.value='未合作';st.dispatchEvent(new Event('change'));
  const plat=f.querySelector('[data-pf-key=platform]');if(plat){plat.value='亚马逊 + 独立站';}
  const prod=f.querySelector('[data-pf-key=product]');if(prod){prod.value='户外家具';}
  const freq=f.querySelector('[data-pf-key=ship_freq]');if(freq){freq.value='每周';}
  f.querySelector('[data-pf-custom-add]').click();
  const rows=[...f.querySelectorAll('[data-pf-custom-row]')];
  const last=rows[rows.length-1];
  if(last){last.querySelector('.pf-custom-label').value='旺季月份';last.querySelector('.pf-custom-value').value='9-11 月货量翻倍';}
  return true})()`);
  await ev(`document.querySelector('#cust-form-save').click();true`);
  await waitFor(`!document.querySelector('#cust-form')`, 10000, 'customer form close');
  await sleep(900);
  await ev(`document.querySelector('#cust-search').value=${JSON.stringify(unique)};document.querySelector('[data-cust-action="search"]').click();true`);
  await waitFor(`document.body.innerText.includes(${JSON.stringify(unique)})`, 10000, 'new customer in list');
  record('新建客户并出现在列表', true, unique);
  const createdCustomer = await ev(`(async()=>{const r=await fetch('/api/customers?search='+encodeURIComponent(${JSON.stringify(unique)})+'&page_size=5');const j=await r.json();return (j.customers&&j.customers[0])?{id:j.customers[0].id,code:j.customers[0].code}:null})()`, true);
  if (!createdCustomer || !createdCustomer.id) throw new Error('could not resolve created customer id');
  const newRow = await ev(`(()=>{const tr=[...document.querySelectorAll('.cust-table tbody tr')].find(x=>x.innerText.includes(${JSON.stringify(unique)}));return tr?tr.innerText:''})()`);
  record('新客户类型为直客且默认未合作', newRow.includes('直客') && newRow.includes('未合作'), newRow.replace(/\s+/g,' ').slice(0,80));
  await shot('customer-created');

  // 5. detail + follow-up
  await ev(`(()=>{const tr=[...document.querySelectorAll('.cust-table tbody tr')].find(x=>x.innerText.includes(${JSON.stringify(unique)}));tr.querySelector('a.cust-company').click();return true})()`);
  await waitFor(`document.body.innerText.includes('客户档案')`, 15000, 'customer detail');
  await sleep(500);
  record('未合作客户详情显示开发过程记录卡', await ev(`!!document.querySelector('#pf-records-card') && document.querySelector('#pf-records-card').innerText.includes('开发过程记录')`));
  const pfCard = await ev(`(() => {
    const card = [...document.querySelectorAll('.pf-card')].find(c => c.innerText.includes('客户画像'));
    if (!card) return null;
    const labels = [...card.querySelectorAll('.pf-grid-direct .pf-label')].map(e => e.textContent.trim());
    const customs = [...card.querySelectorAll('.pf-item-custom')].map(it => it.querySelector('.pf-label').textContent.trim() + '=' + it.querySelector('.pf-value').textContent.trim());
    return { labels, customs, subtitle: card.querySelector('.card-subtitle').innerText.trim() };
  })()`);
  record('直客画像 = 8 个新字段', !!pfCard && pfCard.labels.length === 8, pfCard ? pfCard.labels.join(' / ') : 'no card');
  record('新建时填写的自定义描述已落库', !!pfCard && pfCard.customs.some((x) => x.indexOf('旺季月份=') === 0), pfCard ? pfCard.customs.join(' | ') : '');
  await ev(`document.querySelector('[data-cust-detail-action="add-record"]').click();true`);
  await waitFor(`!!document.querySelector('#pf-record-form')`, 10000, 'record form');
  await ev(`(()=>{const f=document.querySelector('#pf-record-form');f.querySelector('[name=content]').value='UI 自动化跟进：确认客户下周出货计划';f.querySelector('[name=feedback]').value='客户有试单意向';f.querySelector('[name=result]').value='已约定下周电话沟通';f.querySelector('[name=objection]').value='嫌报价偏高，要求再看一版';f.querySelector('[name=next_plan]').value='准备美西海派报价';const nf=f.querySelector('[name=next_follow_at]');if(nf)nf.value='2026-11-05T10:00';return true})()`);
  await ev(`document.querySelector('#pf-rec-save').click();true`);
  await waitFor(`!document.querySelector('#pf-record-form')`, 10000, 'record form close');
  await sleep(1200);
  record('新增跟进后历史出现', await ev(`document.body.innerText.includes('UI 自动化跟进：确认客户下周出货计划')`));
  record('记录保留反馈/结果/卡点字段', await ev(`document.body.innerText.includes('客户有试单意向') && document.body.innerText.includes('已约定下周电话沟通') && document.body.innerText.includes('嫌报价偏高')`));
  await shot('customer-detail-followup');

  // 6. stage change
  await ev(`document.querySelector('[data-cust-detail-action="change-stage"]').click();true`);
  await waitFor(`!!document.querySelector('#cust-stage-select')`, 10000, 'stage modal');
  await ev(`(()=>{const s=document.querySelector('#cust-stage-select');s.value='试单中';s.dispatchEvent(new Event('change'));document.querySelector('#cust-stage-save').click();return true})()`);
  await waitFor(`!document.querySelector('#cust-stage-select')`, 10000, 'stage modal close');
  await sleep(1200);
  record('阶段变更成功并联动合作状态', await ev(`document.body.innerText.includes('试单中') && [...document.querySelectorAll('.cust-badge-line .badge')].some(b=>b.textContent.includes('已合作'))`));
  record('转合作后记录卡切换为合作情况跟进', await ev(`document.querySelector('#pf-records-card').innerText.includes('合作情况跟进')`));

  // 7. transfer
  await ev(`document.querySelector('[data-cust-detail-action="transfer"]').click();true`);
  await waitFor(`!!document.querySelector('#cust-transfer-form')`, 10000, 'transfer modal');
  const targetName = await ev(`(()=>{const s=document.querySelector('#cust-transfer-owner');const opt=[...s.options].find(o=>o.value);return opt?opt.textContent:''})()`);
  await ev(`(()=>{const s=document.querySelector('#cust-transfer-owner');if([...s.options].length<2)return false;s.selectedIndex=1;document.querySelector('#cust-transfer-reason').value='UI 自动化测试转交';document.querySelector('#cust-transfer-submit').click();return true})()`);
  await waitFor(`!!document.querySelector('.confirm-body')`, 8000, 'transfer confirm');
  await ev(`(()=>{const o=[...document.querySelectorAll('.modal-overlay')];const top=o[o.length-1];const b=top&&top.querySelector('.modal-foot .btn-primary, .modal-foot .btn-danger');if(b){b.click();return true}return false})()`);
  await waitFor(`!document.querySelector('#cust-transfer-form')`, 12000, 'transfer modal close');
  await sleep(1200);
  record('客户转交成功并记录历史', await ev(`document.body.innerText.includes('转交历史') && document.body.innerText.includes('UI 自动化测试转交')`), targetName);

  // 8. task complete
  await goto('/tasks?view=upcoming', `document.body.innerText.includes('任务管理') && document.body.innerText.includes('未来任务')`);
  await sleep(700);
  const completeBtn = await ev(`(()=>{const b=document.querySelector('[data-act="complete"]');if(!b)return false;b.click();return true})()`);
  await sleep(1200);
  record('任务完成按钮有响应', completeBtn === true && (await ev(`!!document.querySelector('.toast')`)));

  // 9. settings tabs
  await goto('/settings?tab=logs', `document.body.innerText.includes('操作日志')`);
  await sleep(800);
  record('系统设置操作日志页可访问', await ev(`document.body.innerText.includes('操作日志') && document.querySelectorAll('table tbody tr').length >= 0`));
  await goto('/settings?tab=recycle', `document.body.innerText.includes('回收站')`);
  await sleep(700);
  record('回收站页可访问', await ev(`document.body.innerText.includes('回收站')`));

  // 10. delete UI-created customer via detail (direct route by id)
  await goto(`/customers/${createdCustomer.id}`, `document.body.innerText.includes('客户档案')`);
  await waitFor(`!!document.querySelector('[data-cust-detail-action="delete"]')`, 10000, 'delete button');
  await ev(`document.querySelector('[data-cust-detail-action="delete"]').click();true`);
  await waitFor(`!!document.querySelector('.confirm-body')`, 10000, 'delete confirm');
  await ev(`(()=>{const o=[...document.querySelectorAll('.modal-overlay')];const top=o[o.length-1];const b=top&&top.querySelector('.modal-foot .btn-danger, .modal-foot .btn-primary');if(b){b.click();return true}return false})()`);
  await sleep(1400);
  const deletedCheck = await ev(`(async()=>{const r=await fetch('/api/customers/${createdCustomer.id}');return r.status})()`, true);
  record('管理员删除客户进入回收站', deletedCheck === 404, `detail status=${deletedCheck}`);

  // 11. Console errors
  record('前端无未捕获异常', pageErrors.length === 0, pageErrors.join(' | '));
  record('前端无 console.error', consoleErrors.length === 0, consoleErrors.join(' | '));

  await sleep(300);
} catch (err) {
  console.error('UI TEST CRASHED', err);
  process.exitCode = 1;
} finally {
  console.log('\n=== SUMMARY ===');
  console.log(JSON.stringify(results, null, 2));
  console.log('screenshots:', outDir);
  try { ws && ws.close(); } catch {}
  try { chrome.kill('SIGKILL'); } catch {}
  await sleep(200);
}
