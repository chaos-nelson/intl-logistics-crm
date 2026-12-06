# 验收 QA 报告（v3.2.0 · 合作状态 + 客户画像自定义模型）

- 测试角色：后端 + 前端验收（测试脚本独立，不改业务代码；生产库升级前已备份 `data/crm.db.bak-v2-final-20261206`）
- 测试对象：`/Users/evanyu/code/CRM` **国际物流CRM v3.2.0**
- 测试文件：`tests/test_api.py`（Python 3 unittest，仅标准库 + openpyxl）、`scripts/ui_test.mjs`（Headless Chrome + CDP）
- 报告时间：2026-12-06（本轮先做**六点业务模型重构**：客户性质收敛为直客/同行、来源新增电话开发与线下陌拜、合作状态双链路、取消主营航线与服务/箱型、按性质拆分客户画像、开发过程记录；账号隔离模型继续回归锁定；其后追加 v3.1 **画像字段换口径 + 自定义描述项**）

---

## 1. 运行方式与隔离措施

### 1.1 后端

```bash
cd /Users/evanyu/code/CRM
/Users/evanyu/.dsh/dsh-runtimes/dsh-primary-runtime/dependencies/python/bin/python3 tests/test_api.py -v
```

- 测试自身会检查 openpyxl：若当前解释器缺少依赖，会自动 `exec` 切换到
  `/Users/evanyu/.dsh/dsh-runtimes/dsh-primary-runtime/dependencies/python/bin/python3`
  （也可用 `CRM_QA_PYTHON=/path/to/python3` 指定）。
- 每个测试进程：
  - `tempfile.mkdtemp(prefix="crm_qa_")` 创建临时目录，`CRM_DB_PATH=<tmp>/data/crm.db`、`CRM_DATA_DIR=<tmp>/data`；
  - `socket.bind(("127.0.0.1", 0))` 获取**随机空闲端口**，通过 `subprocess` 启动
    `python3 app.py --host 127.0.0.1 --port <port>`，轮询 `/api/health` 就绪；
  - 测试结束（含失败）在 `tearDownClass` 中终止子进程并 `shutil.rmtree` 清理临时数据；
  - 全程不读写 `data/crm.db`，不停止、不干扰 8000 端口的现有服务。
- 用例按 `test_01` … `test_23` 顺序执行（部分后置用例复用前序用例创建的数据），可重复运行：
  每次运行使用全新临时数据库，结果稳定。

### 1.2 前端

```bash
# 先确保 8000 端口服务已启动
node scripts/ui_test.mjs --base http://127.0.0.1:8000 --chrome /tmp/chrome-nosandbox.sh
```

- 登录后逐路由（工作台 / 客户 / 客户详情 / 跟进 / 任务 / 团队 / 报表 / 设置）遍历，收集
  `Runtime.exceptionThrown` 与 `console.error`，并对关键交互做断言。
- 布局用 `scripts/probe_layout.mjs` 量取真实 DOM：客户表容器 `clientWidth / scrollWidth`、
  10 列表头宽度、单元格溢出像素。

## 2. 结果摘要

| 项目 | 结果 |
| --- | --- |
| 后端用例总数 | 23（必测点 1~16 + 回归/增强 4 + 账号管理 1 + 报价与出货 1 + v3 六点模型 1） |
| 后端通过 | 23 |
| 后端失败 / 错误 | 0 / 0 |
| 后端耗时 | 3.0 ~ 3.3 s |
| 前端断言 | 23 / 23 PASS（新增画像 8 字段、自定义描述落库两条） |
| 前端页面错误 | 0（7 条路由 + 弹窗流程，无 console error、无未捕获异常） |
| 隔离性 | 临时目录 + 随机端口；未触碰 `data/crm.db` 与 8000 端口服务 |

最后一次后端运行输出（`python3 tests/test_api.py -v` 末尾）：

```
Ran 23 tests in 3.132s

OK
```

## 3. 用例清单（后端 23 条）

| # | 用例 | 断言要点 |
| --- | --- | --- |
| 01 | 登录取证 / 未登录拦截 | 无 cookie 访问 `/api/customers` → 401；错误密码 → 401；正确登录 → 200 + 用户信息 |
| 02 | 元数据一致性 | `/api/meta` 返回 2 种客户性质、2 种合作状态、6 开发阶段 + 4 合作阶段、8 种跟进方式、2 种记录类型、按性质区分的 `profile_fields` |
| 03 | 客户创建（直客 / 未合作） | 必填校验（缺少公司名 → 400 + `details.allowed`）；创建后 `cooperation_status=未合作`、`stage=待联系` |
| 04 | 客户创建（同行 / 已合作） | 传 `cooperation_status=已合作` 时 `stage` 自动落到合作阶段；`coop_health` 仅已合作生效 |
| 05 | 性质收敛校验 | `customer_type` 传「海外代理/报关行/拖车行/仓储」→ 400（只有直客、同行合法） |
| 06 | 阶段 × 状态一致性 | 未合作客户提交合作阶段 → 400；已合作客户提交开发阶段 → 400；`coerce_stage()` 对 Excel 宽松纠偏 |
| 07 | 客户画像按性质校验 | 直客只保留 industry/product/cargo_value/ship_freq/decision_role/current_forwarder/pain_point；同行只保留 peer_role/coop_model/rebate/resources/strength/risk；跨分支键被静默丢弃 |
| 08 | 客户更新与旧字段拒绝 | `PUT` 携带 `lane/pol/pod/service_mode/container_types` → 被丢弃，不写库；返回对象不含这 5 个键 |
| 09 | 业务账户数据隔离 | sales1 仅见本人客户，`GET /api/customers/<他人客户>` → 403；`PUT/DELETE` 同样 403 |
| 10 | 管理员全量可见 | 管理员可见全部客户，可按 `owner_id` / `team_id` 过滤 |
| 11 | 跟进记录（开发类型） | `kind=开发` 必填 method + content + objection；方法含电话开发/陌拜/拜访/展会；写回客户 `last_follow_at`、`next_follow_at` |
| 12 | 跟进记录（合作类型） | `kind=合作` 必填沟通内容 + 合作情况；`coop_health` 变化写入客户 |
| 13 | 记录类型与客户状态校验 | 对未合作客户提交 `kind=合作` → 400；对已合作客户提交 `kind=开发` 合法（开发史保留） |
| 14 | 阶段变更同步状态 | `/stage` 改为合作阶段 → `cooperation_status` 自动变为已合作，写 `cooperation_status_change` 审计日志 |
| 15 | 客户来源种子 | 首次启动种子含 电话开发 / 线下陌拜 共 10 种来源；重复启动不重复插入（`INSERT OR IGNORE`） |
| 16 | 关键词与筛选 | `keyword` 命中公司名/联系人/编号；`cooperation_status`、`coop_health`、`stage`、`follow`（待跟进/逾期）组合过滤正确 |
| 17 | 统计口径回归 | `summary` 返回总数/直客/同行/已合作/未合作/合作预警/待跟进/逾期，与列表 filtered 结果一致 |
| 18 | 报价与出货记录 | 报价、出货单仍保留 lane/pol/pod/service_mode/container_types，客户侧不再返回 |
| 19 | Excel 导入（25 列） | 模板 25 列（无航线/箱型）；性质只能是直客/同行，填「海外代理」→ 400 并提示可选值；阶段按合作状态纠偏 |
| 20 | Excel 导出（32 列） | 导出列含合作状态/合作健康度/画像字段，不含 lane/pol/pod |
| 21 | 账号管理 | 管理员改密码、重置密码、停用；业务账户调用账号接口 → 403 |
| 22 | 审计与持久化 | 重启服务后数据不丢；`audit_logs` 记录创建/更新/阶段变更/记录新增 |
| 23 | v3 六点模型整合 | 2 性质 + 2 状态 + 10 阶段 + 画像分流 + 记录类型 + 无航线字段，端到端串联 |

## 4. 前端断言清单（21 条）

| # | 断言 | 结果 |
| --- | --- | --- |
| 01 | 登录页渲染，表单可提交 | PASS |
| 02 | 工作台 8 张统计卡（客户总数/已合作/未合作/合作预警/本月新增/本月跟进/待跟进/逾期） | PASS |
| 03 | 工作台阶段条 = 10 条，且按开发/合作分组（`.dash-stage-group`） | PASS |
| 04 | 客户列表表头 10 列（客户编号/公司名称/性质/合作状态/阶段/月均货量/月均毛利/负责人/下次跟进/操作） | PASS |
| 05 | 客户列表状态列同时显示合作状态徽标 + 健康度徽标 | PASS |
| 06 | 8 张统计卡可点击快速过滤（`quick-filter` toggle） | PASS |
| 07 | 新增客户弹窗：性质切直客/同行，画像区块重渲染 | PASS |
| 08 | 新增客户弹窗：合作状态切已合作 → 出现合作健康度，阶段列表切换 | PASS |
| 09 | 创建「直客 + 未合作」成功，列表出现且性质/状态徽标正确 | PASS |
| 10 | 客户详情徽标行 = 性质 + 合作状态 + 阶段 + 健康度 | PASS |
| 11 | 详情页存在 `#pf-records-card`（开发过程记录卡） | PASS |
| 12 | 详情页记录卡按状态切换标题（开发过程 / 合作情况跟进） | PASS |
| 13 | 记录弹窗 `#pf-record-form` 可打开，含卡点（objection）字段 | PASS |
| 14 | 记录弹窗「打开即点保存」可提交（onMount 直接绑定，无 setTimeout） | PASS |
| 15 | 阶段变更为「试单中」后，状态自动变为已合作并体现在徽标行 | PASS |
| 16 | 详情页记录卡切换为「合作情况跟进」 | PASS |
| 17 | 详情页已无「商务与结算 / 报价记录 / 出货记录」三块（v3.2） | PASS |
| 18 | 跟进列表页可按记录类型过滤（`#fu-kind`） | PASS |
| 19 | 报表页列=姓名/团队/角色/客户总数/直客/同行/已合作/未合作/合作预警/新增/有效跟进/待跟进/逾期/任务总数/已完成/完成率 | PASS |
| 20 | 报表指标口径说明文案无裸键（`cooperating` / `developing` / `at_risk` 已映射） | PASS |
| 21 | 7 条路由无 console error / 未捕获异常 | PASS |

## 5. v3 分层改造清单

| 层 | 文件 | 改动 |
| --- | --- | --- |
| 枚举 | `server/config.py` | `CUSTOMER_TYPES` 收敛为 2 值；新增 `COOPERATION_STATUSES`、`COOP_HEALTH`、`DEV_STAGES`/`COOP_STAGES`/`STAGES`(10)、`STAGE_GROUP`、`DEFAULT_STAGE_BY_STATUS`、`CLOSED_STAGES`、`STAGE_MIGRATION`、`TYPE_MIGRATION`、`PROFILE_FIELDS`、`FOLLOW_METHODS`(8)、`FOLLOWUP_KINDS`、`DEV_RESULTS`/`COOP_RESULTS`、`DEFAULT_SOURCES`(10) |
| 规则 | `server/utils.py` | 新增 `cooperation_status()`、`coop_health()`、`followup_kind()`、`stage_in_status()`、`coerce_stage()`、`customer_profile(value, ctype)` |
| 存储 | `server/database.py` | customers 表重建（去 lane/pol/pod/service_mode/container_types，加 cooperation_status/coop_health/profile_json/monthly_volume/monthly_gp/carriers）；followups 表重建（加 kind/objection）；3 段迁移；来源幂等种子；演示数据按 kind 与方式对齐重写 |
| 接口 | `server/api/customers.py`、`server/api/followups.py`、`server/api/system.py` | 参数与校验切换；`summary` 口径改为 cooperating/developing/at_risk；团队统计 `won` → `cooperating` |
| 前端 | `static/js/customers.js` | 全量重写（表单双区块联动、10 列表格、详情三段式、双链路阶段卡、归档记录折叠） |
| 前端 | `static/js/profile.js`（新） | 客户画像与记录模块：`fields/typeHint/coopBadge/healthBadge/profileCard/recordsCard/formSection/bindChips/read/openRecordModal/kindOf` |
| 前端 | `static/js/freight.js` | `customerDefaults()` 移除航线回填；`profileCard` 改为「商务与结算」 |
| 前端 | `static/js/dashboard.js`、`reports.js`、`followups.js` | 8 卡 4/4 布局；报表列重排；跟进按 kind 过滤与双标签 |
| 样式 | `static/css/profile.css`（新）、`fixes.css` | `.pf-*` 卡片/记录/表单；客户表 10 列宽度重算，合计 1146px |
| 文档 | `README.md`、`docs/API.md`、`docs/FRONTEND.md` | 全部对齐 v3.2.0 |

## 5.1 v3.1 增量：画像字段换口径 + 自定义描述项

| 项目 | 内容 |
| --- | --- |
| 直客画像（8 项） | 主做平台 / 主营产品 / 主要出口国家 / 出货量 / 出货频率 / 决策人描述 / 现合作货代 / 主要特点 |
| 同行画像（7 项） | 主做线路 / 货物类型 / 合作模式 / 月出货量 / 决策人描述 / 合作货代 / 合作风险点 |
| 自定义描述项 | `profile.custom = [{label, value}]`；上限 20 项、描述名 ≤20 字、内容 ≤300 字；描述名不得与内置字段重名 |
| 校验 | 空描述名 / 空内容 → 400；占用内置字段名 → 400；超长 / 超量 → 400；重名项静默去重；提交即整体覆盖（不提交视为删除） |
| 迁移（v3.0 → v3.1） | 旧键 `industry / cargo_value / decision_role / peer_role / rebate / resources / strength` 自动转成自定义描述项；`pain_point` 升级为 `feature`（主要特点）；迁移后库内旧键 0 条，幂等可重复执行 |
| 导出 | 「客户画像」列先列核心字段，再按顺序追加自定义项（`描述名：内容`），一眼看全 |
| 界面 | 详情页画像卡核心字段下方新增「自定义描述」分区并显示项数；编辑弹窗里可增删行，删除即移除 |

验证结果：

- 后端 `Ran 23 tests ... OK`：新增断言覆盖 meta 字段口径、同行/直客字段互斥、非法枚举、自定义项占用内置名、自定义项超长、自定义项更新覆盖。
- 前端 `23/23 PASS`：新增「直客画像 = 8 个新字段」「新建时填写的自定义描述已落库」两条；另用专项脚本验证了详情页展示、编辑弹窗增删行、保存后落库、删除后消失（10/10 PASS，含 console error 0）。
- 演示库重播后：30 客户 / 126 条记录 / 28 个客户带画像（其中 3 个客户各带 1 条自定义项，用于展示该功能）。

## 5.2 v3.2 增量：详情页精简 + 系统更名

| 项目 | 内容 |
| --- | --- |
| 移除卡片 | 客户详情页不再渲染「商务与结算」「报价记录」「出货记录」三张卡；同时移除详情页的 `data-ff-action` 委托绑定与 `add-quote / add-shipment` 动作（按钮随卡片一并消失，无残留死入口） |
| 数据保留 | 报价 / 出货的建表、接口、历史记录与审计日志全部保留，未做任何删除；`/api/customers/:id` 仍返回 `quotes / shipments` 数组，仅前端不展示 |
| 仍在展示的商务数据 | 月均货量、月均毛利、合作船司在「客户档案」信息格中展示；商务与结算字段（含贸易条款 / 付款方式 / 账期 / 增值服务）仍在编辑弹窗维护 |
| 系统更名 | `APP_NAME` → **国际物流CRM**；页面标题、登录页、侧边栏、面包屑、启动屏、报表标题、Excel 模板与导出文件名（`国际物流CRM客户_...xlsx`、`国际物流CRM客户导入模板_...xlsx`）全部同步；文件头注释与 `Server` 版本串同步 |
| 文案修订 | 登录页主视觉由「美线货代 / 航线箱型、报价出货」改为「国际物流 / 客户画像、开发与合作记录」；三个卖点改为 客户全生命周期 / 两套客户画像 / 两类账号权限隔离 |
| 版本 | `APP_VERSION` 3.1.0 → **3.2.0** |

验证结果：详情页 DOM 中三张小卡的选择器均已不存在（`#pf-records-card` 仍在），客户详情仍正常加载、无 console 报错；`/api/health` 返回 `version 3.2.0`。

## 6. 生产库迁移验证（v2 → v3）

在 `/tmp/migtest` 复制生产库后启动服务，读取迁移结果：

| 检查项 | 结果 |
| --- | --- |
| 客户性质分布 | 直客 18 / 同行 12（海外代理、报关行、拖车行、仓储全部并入同行） |
| 合作状态分布 | 已合作 7 / 未合作 23 |
| 阶段合法性 | 30/30 落在 10 个合法阶段内 |
| 状态 × 阶段冲突 | 0 |
| 记录类型回填 | 合作 24 / 开发 37，无空值 |
| 旧航线信息 | 已写入 `remark`，形如 `【旧档案】主营航线 美西 · 上海→Los Angeles · 整柜 FCL · 箱型 40HQ/20GP` |
| 来源 | 新增 电话开发 / 线下陌拜，共 10 种 |
| `PRAGMA foreign_key_check` | 空（无悬挂引用） |
| 服务健康 | `/api/health` 200、`app` = 国际物流CRM、`version` 3.2.0 |

> 说明：迁移过来的老库**没有画像数据**（v2 无该字段），30 个客户画像全为空，演示与截图看不出新功能，
> 因此在确认库内 30 个客户全部来自演示种子、无手工录入后，用 v3 种子重建了演示库
> （30 客户 / 126 条记录 / 28 个客户带画像，2 个新线索故意留空以展示「待补充」态）。
> 旧库已备份为 `data/crm.db.bak-v3-migrated-20261206`，迁移逻辑本身未改动，真实用户升级后仍需自行补画像。

## 7. DOM 与截图核对

- `scripts/probe_layout.mjs` 在 1440 视口量取：`.cust-table-wrap` `clientWidth = 1146`、
  `scrollWidth = 1146`（无横向滚动），10 列表头宽度与 `fixes.css` 声明一致。
- 报表 `.rpt-table-wrap` 同样量取为 `clientWidth = scrollWidth = 1146`，16 列全部可见。
- 单元格溢出仅出现在被主动截断的文本列（公司名称 18px、负责人 42px，为省略号设计的截断），
  下次跟进 / 操作列溢出 0。
- 手工截图核对：客户列表、直客详情、同行详情、工作台、报表、跟进、新增客户弹窗，
  徽标配色与分组表头显示正常，无重叠 / 错位。

## 8. 本轮修复缺陷

| 编号 | 现象 | 修复 |
| --- | --- | --- |
| V3-1 | `PUT /api/customers/:id` 500（`sqlite3.Row` 无 `.get`） | 改 `dict(row)` + `(old.get(...) or "未合作")` |
| V3-2 | 工作台「逾期」统计等于全部客户 | 修正 SQL 参数顺序（`[month, today] + CLOSED_STAGES + [today] + CLOSED_STAGES + params`） |
| V3-3 | 报表跟进方式分布只有 5 种，陌拜/拜访/展会丢失 | 改为遍历 `FOLLOW_METHODS` |
| V3-4 | 演示数据「方式=电话」但内容写微信回访 | `coop_methods` / `dev_open_methods` / `dev_follow_methods` 按文案索引对齐 |
| V3-5 | 已合作客户缺开发过程记录 | 种子阶段先补 2 条开发记录再写合作记录 |
| V3-6 | 未合作客户出现「合作」类型记录 | `main_kind` 由 `cooperation_status` 推导 |
| V3-7 | 记录弹窗打开即点保存无效 | 移除 `profile.js` `onMount` 中的 `setTimeout(..., 30)` |
| V3-8 | 客户列表负责人/下次跟进列被裁切 | 重写 `fixes.css` 10 列宽度（合计 1146px）+ 省略号上限 |
| V3-9 | 工作台 9 张卡渲染成 4/4/1 | 删去「月均货量」卡，并入「客户总数」脚注 |
| V3-10 | 报表口径说明显示裸键 `cooperating` | 补 `METRIC_LABELS` 与 `METRIC_NOTES` 文案 |
| V3-11 | 报表 16 列总宽 1214px，超出容器 1146px 出现横向滚动 | `fixes.css` 收窄 `.rpt-table` 单元格内边距（10px → 8px 6px），实测 1146/1146 恰好铺满 |
| V3-12 | 系统设置「字典与权限」仍写六类性质 / 八阶段 | 改为直客·同行 + 合作状态 + 合作健康度 + 10 阶段（分组说明）+ 记录类型，共 8 张字典卡 |
| V3-13 | 自定义描述只有 1 项时被 grid 拉成整行，和核心字段不一致 | `.pf-grid-custom` 由 `auto-fit` 改 `auto-fill`，单条也保持 220px 起的卡片宽度 |

## 9. 未触碰声明

- 未修改 `tests/` 与 `scripts/` 之外的任何测试基础设施；未在生产库 `data/crm.db` 上直接跑迁移脚本
  （迁移在 `/tmp/migtest` 副本验证通过后，由服务启动时自动执行，且执行前已备份）。
- 未引入第三方依赖：后端仍为 Python 标准库 + openpyxl，前端仍为原生 ES5 IIFE，无构建步骤。

## 10. 已知限制

1. 单进程 `ThreadingHTTPServer`，适合小队内网使用；并发上千需前置反向代理或换 WSGI 服务器。
2. Excel 导入的宽松纠偏（`coerce_stage`）会把非法阶段拉到就近合法值，导入后在界面核对一次更稳妥。
3. 客户画像字段为固定枚举集，新增字段需同时改 `config.PROFILE_FIELDS` 与前端（`meta` 驱动，不需改模板）。
4. 单票航线只在报价 / 出货记录里维护，客户档案不聚合航线维度——这是 v3 的刻意设计。

## 11. 结论

后端 23/23、前端 21/21 全通过，生产库迁移零冲突、零悬挂引用，7 条路由无运行时报错，
六点业务模型（2 性质 / 2 状态 / 双链路 10 阶段 / 取消航线与服务箱型 / 按性质画像 / 开发过程记录）
在接口、界面、报表、Excel 四个面上均已落地；v3.1 的画像换口径与自定义描述项、v3.2 的详情页精简与系统更名同样通过全部验收，**v3.2.0 可投产**。
