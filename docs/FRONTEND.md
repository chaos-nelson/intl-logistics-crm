# 前端开发契约（v3.1 · 合作状态 + 画像自定义模型）

## 目录约定

- `static/index.html`：由 Lead 维护，统一加载全部 CSS/JS。
- `static/css/app.css`：设计令牌、布局、登录、侧边栏、顶栏、按钮、表单、表格、弹窗、Toast、Badge、Pagination 等通用样式（FE1）。
- `static/js/core.js`：Lead 维护。提供 API 客户端、UI 组件、格式化、路由注册。
- `static/js/app.js`：Lead 维护。登录态、Shell、路由分发。
- 页面模块（各功能负责人维护）：
  - `dashboard.js`（FE1）
  - `customers.js` + `customers.css`（客户列表 / 详情 / 表单）
  - `freight.js` + `freight.css`（客户表单里的「商务与结算」字段组；报价/出货卡片自 v3.2 起不再挂载到详情页）
  - `profile.js` + `profile.css`（客户画像、开发过程/合作情况记录、阶段双链路）
  - `followups.js` + `tasks.js` + `tasks.css`（FE3）
  - `accounts.js` + `reports.js` + `settings.js` + `admin.css`（FE4）

**不要修改** `index.html`、`core.js`、`app.js`、`app.css`，也不要修改其他成员的页面文件。需要共享组件/样式时发消息给 Lead 或对应负责人。

## 页面注册

每个页面模块在文件末尾注册：

```js
CRM.pages.dashboard = {
  title: '工作台',
  subtitle: '掌握今天的客户跟进与任务',
  async render(container, route) {
    // route = { name, params, query }
    // container 是 #page-view 中的 .page 容器
  }
};
```

客户详情路由为 `#/customers/123`，`route.params.id` 为字符串。

页面渲染失败时 app.js 会显示错误页；页面内部异步请求需自行 catch 并调用 `CRM.ui.notifyError(err)`。

## CRM.api

```js
await CRM.api.get('/api/customers', {page: 1, page_size: 20, search: 'x'});
await CRM.api.post('/api/customers', {...});
await CRM.api.put('/api/customers/1', {...});
await CRM.api.del('/api/customers/1');
await CRM.api.download('/api/customers/export?' + params, '客户.xlsx'); // 直接触发浏览器下载
await CRM.api.previewWorkbook(file); // File -> POST /api/customers/import/preview，返回 JSON
```

- `get` 自动丢弃空字符串/undefined/null 参数。
- 返回已解析 JSON；`ok:false` 或 HTTP 错误会抛 `Error`，`message` 为后端中文提示，`error.status/error.data` 可读取。
- 401 自动触发全局回登录页。
- 不直接 `fetch`，除非上传/下载等 core 未封装的场景。

## CRM.store

```js
CRM.store.user   // {id, username, name, role: 'admin'|'staff', role_label: '管理员'|'业务账户', team_id, team_name}
CRM.store.meta   // /api/meta 返回：customer_types, type_colors, stages, stage_colors, lanes, service_modes,
                 // container_types, carriers, incoterms, payment_terms, volume_units, value_services, currencies,
                 // quote_statuses, shipment_statuses, pol_options, pod_options, customer_levels, sources, teams,
                 // permissions, admin_capabilities
CRM.store.today  // 'YYYY-MM-DD'
CRM.store.taskBadge // 顶栏任务提醒数（可更新，见 CRM.setTaskBadge(n)）
```

## CRM.ui

所有返回 HTML 字符串的函数都会自动转义，可安全插入。`esc()` 用于自行拼接字符串。

| API | 说明 |
| --- | --- |
| `CRM.ui.esc(v)` | HTML 转义 |
| `CRM.ui.icon(name, size?, cls?)` | 内联 SVG 图标，返回字符串。可用图标名见 core.js 顶部 |
| `CRM.ui.toast(msg, type='success', title?)` | type: success / error / warning / info |
| `CRM.ui.confirm({title,message,confirmText, danger})` | 返回 Promise<boolean>，确认按钮 |
| `CRM.ui.modal({title, subtitle, body, footer, size, onMount, closeOnBackdrop})` | 返回 `{el, close}`；body/footer 支持 HTML 字符串或 Node。`size`: md(默认)/lg/xl |
| `CRM.ui.avatar(name, size=36)` | 彩色首字头像 HTML |
| `CRM.ui.typeBadge(type)` | 客户性质（直客 / 同行，颜色取自 `meta.type_colors`） |
| `CRM.ui.levelBadge(level)` | 普通/重点 |
| `CRM.ui.stageBadge(stage)` | 10 阶段（未合作 6 + 已合作 4，按 `meta.stage_group` 着色） |
| `CRM.ui.taskBadge(status)` | 任务状态 |
| `CRM.ui.emptyState({icon,title,description,actionHtml})` | 空状态 HTML |
| `CRM.ui.pageHeader({title, subtitle, actions})` | 页面标题区 HTML（内容页使用） |
| `CRM.ui.paginationHTML(p)` | 分页 HTML，p 为 API pagination 对象 |
| `CRM.ui.bindPagination(el, cb)` | 绑定分页点击，cb(page) |
| `CRM.ui.formatDate(v)` | `YYYY-MM-DD` |
| `CRM.ui.formatDateTime(v)` | `YYYY-MM-DD HH:mm` |
| `CRM.ui.formatRelative(v)` | “刚刚 / 3 小时前 / 昨天 / 3 天前” |
| `CRM.ui.isOverdue(dateStr)` | 是否早于今天 |
| `CRM.ui.skeleton(n)` | 骨架屏 |
| `CRM.ui.formToObject(form)` | 表单转对象（含 checkbox） |
| `CRM.ui.fillForm(form, data)` | 回填表单 |
| `CRM.ui.debounce(fn, wait)` | 防抖 |
| `CRM.ui.notifyError(err)` | 统一 toast 错误 |
| `CRM.ui.tabs(items, activeKey)` | items = [{key,label,href,count}]，返回 tabs HTML |
| `CRM.ui.statCard({label,value,icon,color,foot})` | 统计卡 HTML |
| `CRM.ui.statusDot(color)` | 小圆点 |
| `CRM.ui.escapeAttr` | 同 esc |
| `CRM.ui.formatNumber(n)` | 千分位 |

## CRM.freight（货代 UI 组件）

`freight.js` 在 `customers.js` 之前加载，提供 `CRM.freight` 与 `CRM.money`，客户列表/详情/表单共用，避免各页重复实现。

```js
CRM.freight.typeBadge(type)              // 客户性质徽章（直客/同行）
CRM.freight.quoteStatusBadge(status)     // 待回复/已接受/已拒绝/已过期
CRM.freight.shipmentStatusBadge(status)  // 已订舱→已签收 / 已取消
CRM.freight.volumeText(customer)         // "42 TEU"（无值返回 —）
CRM.freight.gpText(customer)             // "$19,320"（超过 1 万自动缩写为 $19.32K）
CRM.freight.profileCard(customer, canEdit)   // 商务与结算卡（v3.2 起详情页不再挂载）
CRM.freight.quotesCard(detail, canEdit)      // 报价记录卡（v3.2 起详情页不再挂载）
CRM.freight.shipmentsCard(detail, canEdit)   // 出货记录卡（v3.2 起详情页不再挂载）
CRM.freight.openQuoteModal(customer, quote, onDone)
CRM.freight.openShipmentModal(customer, shipment, onDone)
CRM.freight.confirmDelete(kind, item, onDone)  // kind = 'quote' | 'shipment'
CRM.money(value, currency)               // 金额格式化（USD/RMB）
```

> v3 起航线的 `laneBadge / serviceBadge / laneVisual` 只用于**单票报价与出货**；客户档案不再有航线字段。v3.2 起详情页只保留 `infoCard`（客户档案）、`CRM.profile.profileCard`（客户画像）、`CRM.profile.recordsCard`（开发/合作记录）、归档记录与阶段卡；商务与结算字段仍在编辑表单维护，月均货量/毛利在客户档案信息格里展示。枚举值一律取自 `CRM.store.meta`（`carrierList / valueServiceList` 在 customers.js 中兜底），**不要在页面里硬编码船司 / 增值服务列表**。

## CRM.profile（客户画像与记录）

`profile.js` 在 `freight.js` 之后、`customers.js` 之前加载，提供 `CRM.profile`；客户列表/详情/表单共用，两项业务语义都集中在这里：

```js
CRM.profile.fields(type)                      // 该性质的字段定义（来自 /api/meta.profile_fields）
CRM.profile.typeHint(type)                   // 性质提示文案（type_hints）
CRM.profile.coopBadge(status)                // 未合作 / 已合作
CRM.profile.healthBadge(health)              // 良好 / 正常 / 预警 / 流失风险
CRM.profile.profileCard(customer, canEdit)   // 画像卡：按性质渲染字段组 + 完成度进度条
CRM.profile.recordsCard(detail, canEdit, kindOverride?)
                                             // 开发过程记录 / 合作情况跟进（按客户状态自动切换标题与字段）
                                             // kindOverride 用于渲染另一种记录（详情页归档区）
CRM.profile.profileHint(type)               // 画像口径提示（profile_hints）
CRM.profile.formSection(type, profile)       // 表单里的画像区块（核心字段 + 自定义描述编辑器）
CRM.profile.bindChips(scope)                 // 绑定多选 chip 样式 + 自定义描述的增删（委托，幂等）
CRM.profile.read(scope, type)                // 读取画像值：当前性质字段 + custom（始终回传，空数组=全删）
CRM.profile.openRecordModal(customer, onDone)// 新增记录弹窗（kind 由客户合作状态决定）
CRM.profile.kindOf(customer)                 // → '开发' | '合作'
```

约定：
- 画像字段**只能**来自 `meta.profile_fields`，不要在前端硬编码字段名；提交时把 `CRM.profile.read(form, type)` 的结果放进 `profile` 字段。
- 自定义描述项（`profile.custom`）的编辑行由 `formSection` 生成，`bindChips` 用事件委托处理 `[data-pf-custom-add]` / `[data-pf-custom-del]`；`scope.dataset.pfCustomBound` + `ev.__pfCustomHandled` 双重去重，避免 form 与 wrap 各绑一次导致「点一下加两行」。上限取 `meta.profile_custom.limit`，前端只做提示，服务端仍二次校验。
- 切换客户性质时必须先 `read` 旧性质的值暂存，再整块重渲染 `formSection`，否则另一分支已填内容会丢。
- 记录弹窗提交 `{kind, follow_time, method, content, feedback, result, objection, next_plan, next_follow_at, stage?}`；`kind` 必须与客户当前合作状态一致，否则后端 400。
- 弹窗的 `onMount` 里**立即绑定**事件（core.js 在 onMount 前已挂载内容），不要用 `setTimeout` 延迟绑定，否则「打开即点保存」会失效（v3 已修复该问题）。

## CRM.router / CRM.setTitle

```js
CRM.router.go('/customers/12');
CRM.router.go('/customers?new=1');
CRM.router.current; // {name, params, query}
CRM.setTitle('客户详情', '太平洋桥物流');
```

页面内部 tab/筛选不必须写入 URL，可用局部状态。详情页返回列表使用 `CRM.router.go('/customers')`。

## 通用 CSS 类（app.css 保证）

- 布局：`.page`, `.page-header`, `.page-title`, `.page-subtitle`, `.page-actions`, `.grid`, `.grid-2`, `.grid-3`, `.grid-4`, `.card`, `.card-head`, `.card-title`, `.card-body`, `.card-actions`
- 按钮：`.btn`, `.btn-primary`, `.btn-secondary`, `.btn-ghost`, `.btn-danger`, `.btn-sm`, `.btn-lg`, `.btn-icon`, `.btn[disabled]`
- 表单：`.form-grid`, `.form-field`, `.form-field.full`, `.form-label`, `.req`, `.input`, `.select`, `.textarea`, `.form-hint`, `.form-error`, `.input-group`, `.checkbox`
- 表格：`.table-wrap`, `.data-table`, `.table-actions`, `.table-footer`, `.table-toolbar`, `.empty-row`
- Badge：`.badge`, `.badge-blue/green/amber/red/gray/purple/cyan`, `.badge-dot`
- 弹窗：由 `CRM.ui.modal` 生成，样式已含
- Toast：由 `CRM.ui.toast` 生成
- 筛选：`.filter-bar`, `.filter-row`, `.search-box`, `.filter-select`, `.chips`, `.chip`, `.chip.active`
- 统计：`.stat-card`, `.stat-icon`, `.stat-value`, `.stat-label`, `.stat-foot`
- 其他：`.avatar`, `.muted`, `.text-sm`, `.text-xs`, `.flex`, `.between`, `.center`, `.gap-8`, `.gap-12`, `.mt-*`, `.mb-*`
- 客户/任务等专用样式放各自 CSS，使用独立前缀（如 `.cust-`, `.task-`, `.team-`, `.acct-`, `.rpt-`, `.set-`, `.pf-`, `.ff-`）。
- `profile.css` 负责 `.pf-*`（画像卡/记录时间线/画像表单/自定义描述编辑器 `.pf-custom-*`）与 `.cust-stage-track-split`（双链路阶段）、`.cust-archive`（历史记录折叠）；`fixes.css` 最后加载，负责客户列表 10 列的固定列宽（合计 1146px = 1440 视口下容器宽度），改列必须同步改这里。

## 账号类型与权限（前端判定）

系统只有两类账号：`admin`（管理员）、`staff`（业务账户）。前端用 `app.js` 暴露的两个帮助函数判定，不要自行读 `role` 字符串：

```js
CRM.isAdmin();            // 当前账号是否管理员
CRM.can('can_import');    // 读取 /api/meta.permissions 中的能力标记
```

常用能力标记：`can_manage_accounts`、`can_view_all_customers`、`can_view_audit_logs`、`can_create_customer`、`can_edit_customer`、`can_delete_customer`、`can_transfer`、`can_import`、`can_export`、`can_followup`、`can_manage_tasks`、`can_view_reports`。

- 导航按 `adminOnly` 过滤：`#/accounts`（账号管理）仅管理员可见；旧链接 `#/team` 会被路由重定向到 `#/accounts`。
- 业务账户的按钮显隐同时依据能力标记（例如导入/导出/新增客户/删除客户）。
- 权限项清单来自 `permissions.permission_items`（`{key,label,description,default}`），账号管理页的权限弹窗据此渲染 8 个勾选项。
- 合作状态不是权限概念：业务账户可维护本人客户的状态与健康度，跨账号仍不可见。
- 前端隐藏只是体验优化，越权以服务端 403（`permission_denied`）为准。

## 交互要求

- 所有按钮都必须有真实功能；空占位/装饰按钮禁止。
- 所有写操作成功后刷新本页数据并 `CRM.ui.toast`。
- 删除、转交、离职回收、重置密码、导入确认等危险操作必须二次确认。
- 权限：前端可隐藏按钮，但必须以后端 403 为准；不要假设拥有权限。
- 日期输入使用 `<input type="datetime-local">`，提交格式 `YYYY-MM-DDTHH:mm`；后端接受。
- 每个页面需处理加载态、空状态、错误态。
- 不使用外部 CDN、外部字体、框架；纯原生 JS + CSS，数据来自同源 API。
