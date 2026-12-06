# API 契约（v3.1 · 合作状态 + 画像自定义模型）

所有接口同源，登录态使用 HttpOnly Cookie（`crm_session`）。请求/响应均为 UTF-8 JSON，文件接口返回二进制。
失败响应格式：

```json
{"ok": false, "error": {"message": "中文提示", "code": "forbidden", "details": null}}
```

权限由后端统一执行。除登录、健康检查外均需登录。写接口需携带同源 Origin（浏览器 fetch 自动满足）。

## 认证

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/api/auth/login` | `{username,password}` |
| POST | `/api/auth/logout` | 退出 |
| GET | `/api/auth/me` | 当前用户 |
| POST | `/api/auth/password` | `{old_password,new_password}` |
| GET | `/api/meta` | 字典、团队、来源、权限、服务器时间 |
| GET | `/api/health` | 健康检查（公开） |
| GET | `/api/public-config` | 公开品牌配置；仅 `CRM_SEED_DEMO=1` 时返回演示账号，用于登录页快捷填充 |

## 客户

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/customers` | 查询参数：`search,customer_type(直客\|同行),cooperation_status(未合作\|已合作),coop_health(良好\|正常\|预警\|流失风险),level,stage,payment_term,volume_min,gp_min,has_credit,source,owner_id,team_id,profile_empty=1,follow=pending\|overdue\|has_next,sort=created_at\|last_follow_at\|next_follow_at\|company_name\|monthly_volume\|monthly_gp,order=asc\|desc,page,page_size`；返回 `customers / pagination / summary / filters` |
| POST | `/api/customers` | 创建；字段见下 |
| GET | `/api/customers/:id` | 详情（含跟进/阶段历史/转交/任务/操作日志/可分配负责人/**quotes、shipments、trade_summary**） |
| PUT | `/api/customers/:id` | 编辑档案与阶段（阶段变化自动写历史），不允许直接改 owner |
| POST | `/api/customers/:id/stage` | `{stage}` 阶段变更 |
| DELETE | `/api/customers/:id` | 管理员软删除 |
| GET | `/api/customers/deleted` | 管理员回收站 |
| POST | `/api/customers/:id/restore` | 管理员恢复 |
| POST | `/api/customers/:id/transfer` | 管理员转交 `{to_owner_id,reason}`（业务账户 403） |
| POST | `/api/customers/reclaim` | 管理员离职/跨团队回收 `{from_user_id,to_owner_id,reason}`（业务账户 403） |
| GET | `/api/customers/:id/followups` | 客户跟进记录（详情中已返回；支持 page 可选） |
| POST | `/api/customers/:id/followups` | 新增记录 `{kind?,follow_time,method,content,feedback,result,objection,next_plan,next_follow_at,stage?}`；`kind` 省略时按客户合作状态推断（未合作=开发、已合作=合作），显式传入不匹配的 `kind` 返回 400；若带 `stage` 会同步合作状态 |

客户字段：

| 分组 | 字段 | 说明 |
| --- | --- | --- |
| 必填 | `company_name*`、`customer_type*` | 客户性质：**仅 直客 / 同行**（旧库其它性质迁移为同行） |
| 状态 | `cooperation_status,stage,coop_health` | 合作状态 `未合作\|已合作`；阶段见下（必须属于该状态）；`coop_health` 仅已合作有效 `良好\|正常\|预警\|流失风险`，未合作时强制为空 |
| 档案 | `contact_name,position,phone,wechat,email,website,city,source,level,next_follow_at,remark,owner_id` | 等级 `普通\|重点`；来源含 `电话开发/线下陌拜` |
| 画像 | `profile` | 对象，按性质分支校验：直客 `platform,product,export_countries,shipment_volume,ship_freq,decision_desc,current_forwarder,feature`；同行 `main_routes,cargo_types,coop_model,monthly_volume,decision_desc,coop_forwarder,risk`。非本性质分支的键会被丢弃。另可带 `custom: [{label,value}]` 自定义描述项（任何性质都可用，最多 20 项，描述名 ≤20 字、内容 ≤300 字，描述名不能与内置字段重名，重名项会被拒绝） |
| 商务 | `carriers,monthly_volume,volume_unit,monthly_gp,currency` | 船司**多值**；货量单位 `TEU/柜/票/CBM/KG`；币种 `USD/RMB` |
| 结算 | `incoterms,payment_term,credit_days` | 贸易条款 `FOB/EXW/CIF/DDP/DDU/FCA/CFR`；付款方式 `预付/到付/票结/周结/月结`；账期整数天 |
| 增值 | `value_services` | 多值：报关/拖车/仓储/保险/目的港清关/派送/贴标换标 |

客户对象额外返回：`cooperating`(bool)、`follow_mode`(`开发`/`合作`)、`profile`(对象)、`coop_health`。详情接口仍返回 `quotes / shipments` 数组（历史数据保留），但自 v3.2 起前端不再展示对应卡片。**不再返回** `lane/pol/pod/service_mode/container_types`（航线只在报价与出货记录中存在）。

阶段（10 个）：
- 未合作：`待联系 → 已联系 → 需求确认 → 已报价`，旁支 `暂缓开发`、`已流失`
- 已合作：`试单中 → 稳定合作`，旁支 `暂停合作`、`已终止`

`cooperation_status` 与 `stage` 必须匹配：`POST/PUT` 传 `已合作 + 待联系` 返回 400，`details.allowed` 给出该状态下允许的阶段清单。`POST /stage` 只收 `stage`，服务端按 `STAGE_GROUP` 自动同步合作状态并写 `cooperation_status_change` 日志。

`summary` 字段：`total, peer, direct, cooperating, developing, stable, trialing, at_risk, month_new, volume_total, gp_total, pending, overdue`（`at_risk` = 健康度 预警/流失风险；`volume_total` 仅汇总 TEU、`gp_total` 仅汇总 USD）。

`record_summary`（详情页返回）：`dev_count, coop_count, objection_count, first_touch_at, stage_count`。

## 报价与出货记录

报价/出货记录**不单独授权**：一律先校验客户可见性（`get_customer`），再校验「编辑客户」权限（`can_edit_customer`），业务账户只能维护本人客户的记录。

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/api/customers/:id/quotes` | 新建报价，单号自动生成 `Q2026-0001` |
| PUT | `/api/quotes/:id` | 编辑报价 |
| DELETE | `/api/quotes/:id` | 删除报价（软删除） |
| POST | `/api/customers/:id/shipments` | 新建出货，订舱号自动生成 `BK2026-00001` |
| PUT | `/api/shipments/:id` | 编辑出货 |
| DELETE | `/api/shipments/:id` | 删除出货（软删除） |

报价字段：`lane,pol,pod,service_mode,container_type,carrier,ocean_freight,currency,surcharge,transit_days,valid_from,valid_until,status,remark`；状态 `待回复/已接受/已拒绝/已过期`。

出货字段：`booking_no,bl_no,vessel_voyage,pol,pod,service_mode,container_type,container_qty,carrier,etd,eta,status,gp_amount,currency,remark`；`container_qty` 最小 1；状态 `已订舱/已放舱/已开船/已到港/已签收/已取消`。

`trade_summary`：`quote_count, quote_accepted, quote_pending, shipment_count, shipment_active, container_total, gp_total`。

## 跟进记录与任务

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/followups` | `search,user_id,customer_id,kind(开发\|合作),method,from,to,page,page_size`；返回 `summary.dev_count / summary.coop_count` |
| GET | `/api/tasks` | `view=today\|upcoming\|overdue\|completed\|cancelled\|all,search,owner_id,customer_id,status,page,page_size` |
| POST | `/api/tasks` | `{title,description,customer_id?,owner_id?,due_at*}` |
| PUT | `/api/tasks/:id` | 编辑，含负责人/状态/截止时间 |
| POST | `/api/tasks/:id/complete` | 完成 |
| POST | `/api/tasks/:id/reopen` | 重新打开 |
| DELETE | `/api/tasks/:id` | 软删除 |

## 账号与团队

账号只有两类：`admin`（管理员）与 `staff`（业务账户）。团队只是组织归属与统计分组，不产生跨账号数据权限。

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/users` | 管理员账号列表，`search,team_id,role,status`；返回 `users` 与 `permission_items` |
| POST | `/api/users` | 管理员新增 `{username,name,role:admin\|staff,team_id?,password,phone?,email?,status?,permissions?}` |
| PUT | `/api/users/:id` | 管理员编辑资料/类型/团队/状态，可携带 `permissions`（等价于配置权限） |
| PUT | `/api/users/:id/permissions` | 管理员配置业务账户权限 `{permissions:{key:bool,...}}`，支持增量提交；管理员账号返回 400 |
| POST | `/api/users/:id/reset-password` | 管理员重置密码 `{password}`，重置后该账号所有会话失效 |
| DELETE | `/api/users/:id` | 管理员停用并软删除（保留历史客户/跟进，可回收客户），不能删除自己或最后一个管理员 |
| GET | `/api/users/options` | 可分配负责人选项：管理员为全部启用账号，业务账户只有本人 |
| GET | `/api/teams` | 权限范围内团队 |
| POST/PUT/DELETE | `/api/teams`、`/api/teams/:id` | 管理员；组长必须是本团队的启用业务账户 |
| GET | `/api/teams/:id/members` | 团队成员及客户开发统计（管理员） |

### 业务账户权限项

`permission_items` 下发可配置项清单，权限键固定为：

`customer_create`、`customer_edit`、`customer_delete`、`customer_followup`、`customer_import`、`customer_export`、`task_manage`、`report_view`。

默认值见 `server/config.py` 的 `DEFAULT_BUSINESS_PERMISSIONS`（删除客户默认关闭，其余默认开启）。管理员账户在权限判断中始终为全部通过，无需也不允许配置。缺权限时接口返回 `403`，错误码 `permission_denied`。

### `/api/meta` 权限块

```json
{
  "permissions": {
    "is_admin": false, "is_staff": true,
    "can_manage_accounts": false, "can_manage_teams": false, "can_manage_sources": false,
    "can_view_all_customers": false, "can_view_audit_logs": false,
    "can_view_customer": true,
    "can_create_customer": true, "can_edit_customer": true, "can_delete_customer": false,
    "can_transfer": false, "can_import": true, "can_export": true,
    "can_followup": true, "can_manage_tasks": true, "can_view_reports": true,
    "permission_items": [ ... ]
  },
  "admin_capabilities": [ "中文能力说明", "..." ]
}
```

## 报表、工作台、日志

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/dashboard` | 个人工作台；管理员为全公司并附 `team_summary`（全公司）与 `team_breakdown`（按团队）；业务账户仅本人，`team_summary` 为 null |
| GET | `/api/reports` | `from,to,team_id,user_id`；业务账户仅本人一行，传 `team_id` 返回 403；管理员为全部账号，可按团队/账号筛选；含趋势/阶段分布/方式分布/口径说明 |
| GET | `/api/logs` | 管理员操作日志 `action,entity_type,actor_id,search,from,to,page` |
| GET | `/api/imports` | 管理员导入历史 |

## 客户来源

`GET /api/sources`；`POST /api/sources`；`PUT /api/sources/:id`；`DELETE /api/sources/:id`（管理员，已被客户使用时必须停用而非删除）。

## Excel

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/customers/import/template` | 下载 xlsx 模板（**25 列**；含填写说明、可分配负责人、取值参考） |
| POST | `/api/customers/import/preview` | `{filename,content_base64}` → 行级预览、错误、疑似重复（含文件内部公司/电话/邮箱重复）、draft_id |
| POST | `/api/customers/import/confirm` | `{draft_id,duplicate_action:skip\|import}` → 成功/跳过/失败明细 |
| GET | `/api/customers/export` | 按当前筛选及权限导出 xlsx（**32 列**，含合作状态 / 合作健康度 / 客户画像合并列） |

## 元数据（`/api/meta`）

除团队、来源、权限外，`/api/meta` 还下发：`customer_types, type_colors, type_hints, cooperation_statuses, cooperation_colors, coop_health, coop_health_colors, stages, stage_colors, dev_stages, coop_stages, stage_group, default_stage_by_status, profile_fields, followup_kinds, dev_results, coop_results, follow_methods, carriers, incoterms, payment_terms, volume_units, value_services, currencies, quote_statuses, shipment_statuses, pol_options, pod_options`，前端不得硬编码这些枚举。

`profile_fields` 结构：`{"直客": [{key,label,type,options?,placeholder?}...], "同行": [...]}`，`type ∈ text|select|multi|textarea`；前端据此渲染画像表单与详情网格。`profile_hints` 是两种画像的业务口径说明；`profile_custom` 下发自定义描述项的限制：`{key:'custom', label:'自定义描述', limit:20, label_max:20, value_max:300}`。`stage_group` 是 阶段 → 合作状态 的映射，`default_stage_by_status` 是切换合作状态时的默认阶段。

## 关键业务口径

- 客户性质固定两类（直客/同行）；合作状态两类（未合作/已合作）；阶段固定十种并与合作状态绑定（未合作：待联系/已联系/需求确认/已报价/暂缓开发/已流失；已合作：试单中/稳定合作/暂停合作/已终止）；合作健康度四种（良好/正常/预警/流失风险，仅已合作有效）；等级固定两种。
- 跟进记录带 `kind`（开发/合作），必须与客户当前合作状态一致；`objection` 在开发阶段表示「卡点/异议」，在合作阶段表示「异常/问题」。
- 客户画像按性质存 `profile`，服务端只保留当前性质分支的字段；切换性质不会把另一分支的数据带进来。
- 自定义描述项存于 `profile.custom`，与核心字段一起校验：空描述名/空内容被丢弃，占用内置字段名或超长直接 400；提交时整体覆盖（不提交即视为删除）。
- 从 v3.0 升级时，旧画像键（`industry/cargo_value/decision_role/peer_role/rebate/resources/strength`）会自动转成 `custom` 里的自定义项，`pain_point` 升级为 `feature`（主要特点），不丢数据。
- 工作台/报表的 `at_risk` 口径：`coop_health IN ('预警','流失风险')`；`cooperating` 口径：`cooperation_status='已合作'`（含试单中/稳定合作/暂停合作/已终止）。
- 报价与出货记录归属于客户，客户删除（软删除）后随客户一起不可见；记录本身也做软删除。
- 客户可见范围：管理员全公司；业务账户**只有本人负责的客户**（同团队、跨团队均不可见；`owner_id`/`team_id` 过滤不会放大范围）。
- 任务可见范围：管理员全部；业务账户只有本人任务，创建/编辑时 `owner_id` 强制为本人。
- 客户转交、离职回收、回收站、账号管理、操作日志、导入记录：仅管理员。
- 业务账户的可写操作由权限项控制，关闭后对应接口返回 `403 permission_denied`；查看本人客户详情不受权限项影响。
- 最近跟进时间只向前更新；新增跟进填了下次跟进时间才覆盖客户下次跟进时间。
- 新增客户、跟进、任务、阶段变更、转交、删除、恢复、导入、导出、**报价/出货的新增修改删除**、账号（创建/编辑/权限变更/重置密码/删除）、团队/来源变更均写审计日志。
- 软删除：客户删除进入回收站，任务软删除，账号停用并软删除后保留历史客户与跟进。
