"""Customer CRUD, filtering, stage changes, transfer/reclaim and follow-up records."""
from __future__ import annotations

import json
from datetime import datetime, timedelta

from ..config import (
    CLOSED_STAGES,
    COOP_STAGES,
    COOPERATION_STATUSES,
    CUSTOMER_LEVELS,
    CUSTOMER_TYPES,
    DEV_STAGES,
    FOLLOW_METHODS,
    STAGES,
    STAGE_GROUP,
    now,
    today,
)
from ..database import audit, connect, insert_customer
from ..permissions import (
    Principal,
    assignable_users,
    can_delete_customer,
    can_edit_customer,
    can_transfer_customer,
    customer_permissions,
    customer_scope,
    ensure_owner_allowed,
    get_customer,
    require_admin,
    require_permission,
)
from ..routing import route
from ..utils import (
    ApiError,
    bool_arg,
    carriers,
    coop_health,
    cooperation_status,
    currency,
    customer_level,
    customer_profile,
    customer_type,
    follow_method,
    followup_kind,
    incoterms,
    int_arg,
    json_loads,
    normalize_company,
    normalize_phone,
    number,
    parse_dt,
    payment_term,
    safe_like,
    split_multi,
    stage,
    stage_in_status,
    text,
    validate_page,
    valid_email,
    value_services,
    volume_unit,
)

CUSTOMER_SELECT = """
SELECT c.*,
       ow.name AS owner_name, ow.username AS owner_username, ow.team_id AS owner_team_id,
       od.name AS original_developer_name,
       cr.name AS creator_name,
       t.name AS team_name,
       db.name AS deleter_name,
       (SELECT COUNT(*) FROM followups f WHERE f.customer_id=c.id) AS followup_count,
       (SELECT f.content FROM followups f WHERE f.customer_id=c.id ORDER BY f.follow_time DESC, f.id DESC LIMIT 1) AS latest_followup_content,
       (SELECT f.method FROM followups f WHERE f.customer_id=c.id ORDER BY f.follow_time DESC, f.id DESC LIMIT 1) AS latest_followup_method
FROM customers c
LEFT JOIN users ow ON ow.id=c.owner_id
LEFT JOIN users od ON od.id=c.original_developer_id
LEFT JOIN users cr ON cr.id=c.created_by
LEFT JOIN users db ON db.id=c.deleted_by
LEFT JOIN teams t ON t.id=c.team_id
"""

SORT_FIELDS = {
    "created_at": "c.created_at",
    "last_follow_at": "c.last_follow_at",
    "next_follow_at": "c.next_follow_at",
    "company_name": "c.company_name",
    "updated_at": "c.updated_at",
    # 货代视角：直接按月货量 / 月毛利排序，快速找出高价值客户
    "monthly_volume": "c.monthly_volume",
    "monthly_gp": "c.monthly_gp",
}


def serialize_customer(row, principal: Principal | None = None) -> dict:
    data = {
        "id": row["id"],
        "code": row["code"],
        "company_name": row["company_name"],
        "customer_type": row["customer_type"],
        "contact_name": row["contact_name"],
        "position": row["position"],
        "phone": row["phone"],
        "wechat": row["wechat"],
        "email": row["email"],
        "website": row["website"],
        "city": row["city"],
        "source": row["source"],
        "level": row["level"],
        "cooperation_status": row["cooperation_status"] if "cooperation_status" in row.keys() else "未合作",
        "coop_health": row["coop_health"] if "coop_health" in row.keys() else "",
        "profile": json_loads(row["profile_json"], {}) if "profile_json" in row.keys() else {},
        "carriers": split_multi(row["carriers"]) if "carriers" in row.keys() else [],
        "monthly_volume": row["monthly_volume"] if "monthly_volume" in row.keys() else 0,
        "volume_unit": row["volume_unit"] if "volume_unit" in row.keys() else "TEU",
        "monthly_gp": row["monthly_gp"] if "monthly_gp" in row.keys() else 0,
        "currency": row["currency"] if "currency" in row.keys() else "USD",
        "incoterms": row["incoterms"] if "incoterms" in row.keys() else "",
        "payment_term": row["payment_term"] if "payment_term" in row.keys() else "",
        "credit_days": row["credit_days"] if "credit_days" in row.keys() else 0,
        "value_services": split_multi(row["value_services"]) if "value_services" in row.keys() else [],
        "owner_id": row["owner_id"],
        "owner_name": row["owner_name"],
        "owner_username": row["owner_username"],
        "original_developer_id": row["original_developer_id"],
        "original_developer_name": row["original_developer_name"],
        "team_id": row["team_id"],
        "team_name": row["team_name"],
        "stage": row["stage"],
        "last_follow_at": row["last_follow_at"],
        "next_follow_at": row["next_follow_at"],
        "remark": row["remark"],
        "created_at": row["created_at"],
        "created_by": row["created_by"],
        "creator_name": row["creator_name"],
        "updated_at": row["updated_at"],
        "deleted_at": row["deleted_at"],
        "deleter_name": row["deleter_name"] if "deleter_name" in row.keys() else None,
        "followup_count": row["followup_count"] if "followup_count" in row.keys() else 0,
        "latest_followup_content": row["latest_followup_content"] if "latest_followup_content" in row.keys() else None,
        "latest_followup_method": row["latest_followup_method"] if "latest_followup_method" in row.keys() else None,
    }
    data["cooperating"] = data["cooperation_status"] == "已合作"
    # 未合作客户跟的是开发过程，已合作客户跟的是合作情况，前端据此切换记录卡与话术
    data["follow_mode"] = "合作" if data["cooperating"] else "开发"
    data["is_overdue"] = bool(
        data["next_follow_at"]
        and data["stage"] not in CLOSED_STAGES
        and data["next_follow_at"][:10] < today()
    )
    data["is_today"] = bool(data["next_follow_at"] and data["next_follow_at"][:10] == today())
    data["is_pending"] = bool(
        data["next_follow_at"] and data["stage"] not in CLOSED_STAGES and data["next_follow_at"][:10] >= today()
    )
    if principal:
        data["permissions"] = customer_permissions(principal, row)
    return data


def _build_filters(ctx, principal: Principal, *, include_deleted=False, extra_where=None, extra_params=None):
    clauses = []
    params = []
    if not include_deleted:
        clauses.append("c.deleted_at IS NULL")
    if extra_where:
        clauses.append(extra_where)
        params.extend(extra_params or [])
    scope_sql, scope_params = customer_scope(principal, "c")
    clauses.append(scope_sql)
    params.extend(scope_params)
    q = ctx.query
    search = text(q.get("search"), "搜索", max_len=100)
    if search:
        like = safe_like(search)
        clauses.append("(c.company_name LIKE ? ESCAPE '\\' OR c.contact_name LIKE ? ESCAPE '\\' OR c.phone LIKE ? ESCAPE '\\')")
        params += [like, like, like]
    if q.get("customer_type"):
        clauses.append("c.customer_type=?")
        params.append(customer_type(q.get("customer_type")))
    if q.get("level"):
        clauses.append("c.level=?")
        params.append(customer_level(q.get("level")))
    if q.get("stage"):
        clauses.append("c.stage=?")
        params.append(stage(q.get("stage")))
    if q.get("cooperation_status"):
        clauses.append("c.cooperation_status=?")
        params.append(cooperation_status(q.get("cooperation_status")))
    if q.get("coop_health"):
        clauses.append("c.coop_health=?")
        params.append(coop_health(q.get("coop_health")))
    if q.get("profile_empty") in ("1", "true"):
        clauses.append("(c.profile_json='{}' OR c.profile_json='')")
    if q.get("payment_term"):
        clauses.append("c.payment_term=?")
        params.append(payment_term(q.get("payment_term")))
    if q.get("volume_min"):
        clauses.append("c.monthly_volume>=?")
        params.append(number(q.get("volume_min"), "货量下限"))
    if q.get("gp_min"):
        clauses.append("c.monthly_gp>=?")
        params.append(number(q.get("gp_min"), "毛利下限"))
    if q.get("has_credit"):
        clauses.append("c.credit_days>0")
    if q.get("source"):
        clauses.append("c.source=?")
        params.append(text(q.get("source"), "来源", max_len=100))
    if q.get("owner_id"):
        clauses.append("c.owner_id=?")
        params.append(int_arg(q.get("owner_id"), 0, minimum=0, maximum=10**9))
    if q.get("team_id"):
        clauses.append("c.team_id=?")
        params.append(int_arg(q.get("team_id"), 0, minimum=0, maximum=10**9))
    follow = q.get("follow")
    if follow in ("pending", "overdue"):
        closed_marks = ",".join(["?"] * len(CLOSED_STAGES))
        if follow == "pending":
            clauses.append(
                "c.next_follow_at IS NOT NULL AND substr(c.next_follow_at,1,10) >= ? "
                f"AND c.stage NOT IN ({closed_marks})"
            )
        else:
            clauses.append(
                "c.next_follow_at IS NOT NULL AND substr(c.next_follow_at,1,10) < ? "
                f"AND c.stage NOT IN ({closed_marks})"
            )
        params.append(today())
        params.extend(CLOSED_STAGES)
    elif follow == "has_next":
        clauses.append("c.next_follow_at IS NOT NULL")
    if q.get("created_from"):
        dt = parse_dt(q.get("created_from"), "创建开始日期", date_only_time="00:00:00")
        clauses.append("c.created_at >= ?")
        params.append(dt.strftime("%Y-%m-%d %H:%M:%S"))
    if q.get("created_to"):
        dt = parse_dt(q.get("created_to"), "创建结束日期", date_only_time="23:59:59")
        clauses.append("c.created_at <= ?")
        params.append(dt.strftime("%Y-%m-%d %H:%M:%S"))
    return " AND ".join(clauses), params


def customer_query(ctx, principal: Principal, *, include_deleted=False) -> tuple[str, str, list]:
    where_sql, params = _build_filters(ctx, principal, include_deleted=include_deleted)
    sort_key = ctx.query.get("sort", "created_at")
    order_col = SORT_FIELDS.get(sort_key, "c.created_at")
    order = "ASC" if str(ctx.query.get("order", "desc")).lower() == "asc" else "DESC"
    sql = f"{CUSTOMER_SELECT} WHERE {where_sql} ORDER BY {order_col} {order}, c.id DESC"
    count_sql = f"SELECT COUNT(*) FROM customers c WHERE {where_sql}"
    return sql, count_sql, params


@route("GET", r"/api/customers", description="客户列表")
def list_customers(ctx):
    page, page_size = validate_page(ctx.query.get("page"), ctx.query.get("page_size"))
    sql, count_sql, params = customer_query(ctx, ctx.user)
    total = ctx.conn.execute(count_sql, params).fetchone()[0]
    rows = ctx.conn.execute(sql + " LIMIT ? OFFSET ?", params + [page_size, (page - 1) * page_size]).fetchall()
    scope_sql, scope_params = customer_scope(ctx.user, "c")
    closed_marks = ",".join(["?"] * len(CLOSED_STAGES))
    summary = ctx.conn.execute(
        f"""SELECT COUNT(*) AS total,
                  SUM(CASE WHEN c.customer_type='同行' THEN 1 ELSE 0 END) AS peer,
                  SUM(CASE WHEN c.customer_type='直客' THEN 1 ELSE 0 END) AS direct,
                  SUM(CASE WHEN c.cooperation_status='已合作' THEN 1 ELSE 0 END) AS cooperating,
                  SUM(CASE WHEN c.cooperation_status='未合作' THEN 1 ELSE 0 END) AS developing,
                  SUM(CASE WHEN c.stage='稳定合作' THEN 1 ELSE 0 END) AS stable,
                  SUM(CASE WHEN c.stage='试单中' THEN 1 ELSE 0 END) AS trialing,
                  SUM(CASE WHEN c.coop_health IN ('预警','流失风险') THEN 1 ELSE 0 END) AS at_risk,
                  SUM(CASE WHEN substr(c.created_at,1,7)=? THEN 1 ELSE 0 END) AS month_new,
                  SUM(CASE WHEN c.volume_unit='TEU' THEN c.monthly_volume ELSE 0 END) AS volume_total,
                  SUM(CASE WHEN c.currency='USD' THEN c.monthly_gp ELSE 0 END) AS gp_total,
                  SUM(CASE WHEN c.next_follow_at IS NOT NULL AND substr(c.next_follow_at,1,10)>=? AND c.stage NOT IN ({closed_marks}) THEN 1 ELSE 0 END) AS pending,
                  SUM(CASE WHEN c.next_follow_at IS NOT NULL AND substr(c.next_follow_at,1,10)<? AND c.stage NOT IN ({closed_marks}) THEN 1 ELSE 0 END) AS overdue
           FROM customers c WHERE c.deleted_at IS NULL AND {scope_sql}""",
        [now().strftime("%Y-%m"), today()] + list(CLOSED_STAGES) + [today()] + list(CLOSED_STAGES) + scope_params,
    ).fetchone()
    return {
        "ok": True,
        "customers": [serialize_customer(r, ctx.user) for r in rows],
        "pagination": {
            "page": page,
            "page_size": page_size,
            "total": total,
            "pages": max(1, (total + page_size - 1) // page_size),
        },
        "summary": {k: (round(summary[k], 2) if isinstance(summary[k], float) else (summary[k] or 0)) for k in summary.keys()},
        "filters": {
            "search": ctx.query.get("search", ""),
            "customer_type": ctx.query.get("customer_type", ""),
            "level": ctx.query.get("level", ""),
            "stage": ctx.query.get("stage", ""),
            "cooperation_status": ctx.query.get("cooperation_status", ""),
            "coop_health": ctx.query.get("coop_health", ""),
            "payment_term": ctx.query.get("payment_term", ""),
            "source": ctx.query.get("source", ""),
            "owner_id": ctx.query.get("owner_id", ""),
            "team_id": ctx.query.get("team_id", ""),
            "follow": ctx.query.get("follow", ""),
            "has_credit": ctx.query.get("has_credit", ""),
            "sort": ctx.query.get("sort", "created_at"),
            "order": ctx.query.get("order", "desc"),
        },
    }


def _customer_fields(d, *, partial=False, existing=None):
    """Validate and normalize the customer profile payload."""
    existing = existing or {}

    def get(key, default=""):
        return d[key] if key in d else (existing.get(key, default) if existing else default)

    company = text(get("company_name", ""), "公司名称", required=True, max_len=200)
    ctype = customer_type(get("customer_type", ""))
    contact = text(get("contact_name", ""), "联系人", max_len=80)
    position = text(get("position", ""), "职位", max_len=80)
    phone = text(get("phone", ""), "联系电话", max_len=50)
    wechat = text(get("wechat", ""), "微信或其他社交联系方式", max_len=100)
    email = text(get("email", ""), "邮箱", max_len=120)
    if email and not valid_email(email):
        raise ApiError("邮箱格式不正确")
    website = text(get("website", ""), "公司官网", max_len=200)
    city = text(get("city", ""), "公司所在城市", max_len=80)
    source = text(get("source", ""), "客户来源", max_len=100)
    level = customer_level(get("level", "普通"))
    status_value = cooperation_status(get("cooperation_status", "未合作"))
    stage_value = stage_in_status(status_value, stage(get("stage", "待联系")))
    health_value = coop_health(get("coop_health", "正常" if status_value == "已合作" else ""))
    if status_value == "未合作":
        health_value = ""
    # 客户画像：只接受与当前客户性质匹配的字段（直客看货 / 同行看资源）
    profile_value = customer_profile(get("profile", None), ctype)
    remark = text(get("remark", ""), "备注", max_len=5000)
    next_follow_at = parse_dt(get("next_follow_at"), "下次跟进时间")
    carrier_value = carriers(get("carriers", ""))
    volume_value = number(get("monthly_volume", 0), "月均货量", maximum=10_000_000)
    unit_value = volume_unit(get("volume_unit", "TEU"))
    gp_value = number(get("monthly_gp", 0), "月均毛利", maximum=100_000_000)
    currency_value = currency(get("currency", "USD"))
    incoterms_value = incoterms(get("incoterms", ""))
    payment_value = payment_term(get("payment_term", ""))
    credit_value = int(number(get("credit_days", 0), "账期天数", maximum=365))
    services_value = value_services(get("value_services", ""))
    return {
        "company_name": company,
        "customer_type": ctype,
        "contact_name": contact,
        "position": position,
        "phone": phone,
        "wechat": wechat,
        "email": email,
        "website": website,
        "city": city,
        "source": source,
        "level": level,
        "cooperation_status": status_value,
        "stage": stage_value,
        "coop_health": health_value,
        "profile": profile_value,
        "next_follow_at": next_follow_at.strftime("%Y-%m-%d %H:%M:%S") if next_follow_at else None,
        "remark": remark,
        "carriers": carrier_value,
        "monthly_volume": volume_value,
        "volume_unit": unit_value,
        "monthly_gp": gp_value,
        "currency": currency_value,
        "incoterms": incoterms_value,
        "payment_term": payment_value,
        "credit_days": credit_value,
        "value_services": services_value,
    }


@route("POST", r"/api/customers", description="新增客户")
def create_customer(ctx):
    require_permission(ctx.user, "customer_create", "当前业务账户未被授予“新增客户”权限")
    d = ctx.json_body()
    fields = _customer_fields(d)
    if ctx.user.is_admin:
        owner_id = d.get("owner_id") or ctx.user.id
    else:
        # 业务账户只能把客户建在自己名下，忽略任何越权负责人参数。
        owner_id = ctx.user.id
    owner = ensure_owner_allowed(ctx.conn, ctx.user, owner_id)
    team_id = owner["team_id"]
    ts = now().strftime("%Y-%m-%d %H:%M:%S")
    data = {
        **fields,
        "profile_json": json.dumps(fields.pop("profile"), ensure_ascii=False, sort_keys=True),
        "owner_id": owner["id"],
        "team_id": team_id,
        "original_developer_id": owner["id"],
        "created_by": ctx.user.id,
        "created_at": ts,
        "updated_at": ts,
        "next_follow_at": fields["next_follow_at"],
    }
    cid = insert_customer(ctx.conn, data)
    ctx.conn.execute(
        "INSERT INTO stage_history(customer_id,from_stage,to_stage,operator_id,changed_at) VALUES (?,?,?,?,?)",
        (cid, None, fields["stage"], ctx.user.id, ts),
    )
    audit(ctx.conn, ctx.user.id, "create_customer", "customer", cid,
          {"company": fields["company_name"], "owner": owner["name"], "type": fields["customer_type"]}, ctx.ip)
    code = ctx.conn.execute("SELECT code FROM customers WHERE id=?", (cid,)).fetchone()["code"]
    return {"ok": True, "id": cid, "code": code, "message": "客户创建成功"}


@route("GET", r"/api/customers/(?P<customer_id>\d+)", description="客户详情")
def get_customer_detail(ctx, customer_id):
    cid = int(customer_id)
    customer = get_customer(ctx.conn, ctx.user, cid)
    followups = ctx.conn.execute(
        """SELECT f.*, u.name AS user_name, u.role AS user_role
           FROM followups f LEFT JOIN users u ON u.id=f.user_id
           WHERE f.customer_id=? ORDER BY f.follow_time DESC, f.id DESC""",
        (cid,),
    ).fetchall()
    stages = ctx.conn.execute(
        """SELECT sh.*, u.name AS operator_name FROM stage_history sh
           LEFT JOIN users u ON u.id=sh.operator_id
           WHERE sh.customer_id=? ORDER BY sh.changed_at ASC, sh.id ASC""",
        (cid,),
    ).fetchall()
    transfers = ctx.conn.execute(
        """SELECT tr.*, fo.name AS from_owner_name, too.name AS to_owner_name, op.name AS operator_name
           FROM customer_transfers tr
           LEFT JOIN users fo ON fo.id=tr.from_owner_id
           LEFT JOIN users too ON too.id=tr.to_owner_id
           LEFT JOIN users op ON op.id=tr.operator_id
           WHERE tr.customer_id=? ORDER BY tr.transferred_at ASC, tr.id ASC""",
        (cid,),
    ).fetchall()
    tasks = ctx.conn.execute(
        """SELECT t.*, u.name AS owner_name, cr.name AS creator_name
           FROM tasks t LEFT JOIN users u ON u.id=t.owner_id LEFT JOIN users cr ON cr.id=t.created_by
           WHERE t.customer_id=? AND t.deleted_at IS NULL ORDER BY t.due_at DESC LIMIT 50""",
        (cid,),
    ).fetchall()
    logs = ctx.conn.execute(
        """SELECT a.*, u.name AS actor_name FROM audit_logs a LEFT JOIN users u ON u.id=a.actor_id
           WHERE a.entity_type='customer' AND a.entity_id=? ORDER BY a.created_at DESC, a.id DESC LIMIT 100""",
        (cid,),
    ).fetchall()
    available_owners = [
        {
            "id": u["id"],
            "name": u["name"],
            "username": u["username"],
            "role": u["role"],
            "role_label": {"admin": "管理员", "staff": "业务账户"}[u["role"]],
            "team_id": u["team_id"],
            "team_name": u["team_name"],
        }
        for u in assignable_users(ctx.conn, ctx.user)
    ]
    quotes = ctx.conn.execute(
        """SELECT q.*, u.name AS creator_name FROM quotes q LEFT JOIN users u ON u.id=q.created_by
           WHERE q.customer_id=? AND q.deleted_at IS NULL
           ORDER BY q.created_at DESC, q.id DESC LIMIT 60""",
        (cid,),
    ).fetchall()
    shipments = ctx.conn.execute(
        """SELECT s.*, u.name AS creator_name FROM shipments s LEFT JOIN users u ON u.id=s.created_by
           WHERE s.customer_id=? AND s.deleted_at IS NULL
           ORDER BY COALESCE(s.etd, s.created_at) DESC, s.id DESC LIMIT 60""",
        (cid,),
    ).fetchall()
    record = ctx.conn.execute(
        """SELECT
              (SELECT COUNT(*) FROM followups WHERE customer_id=? AND kind='开发') AS dev_count,
              (SELECT COUNT(*) FROM followups WHERE customer_id=? AND kind='合作') AS coop_count,
              (SELECT COUNT(*) FROM followups WHERE customer_id=? AND objection<>'') AS objection_count,
              (SELECT MIN(follow_time) FROM followups WHERE customer_id=?) AS first_touch_at,
              (SELECT COUNT(*) FROM stage_history WHERE customer_id=?) AS stage_count
        """,
        (cid,) * 5,
    ).fetchone()
    trade = ctx.conn.execute(
        """SELECT
              (SELECT COUNT(*) FROM quotes WHERE customer_id=? AND deleted_at IS NULL) AS quote_count,
              (SELECT COUNT(*) FROM quotes WHERE customer_id=? AND deleted_at IS NULL AND status='已接受') AS quote_accepted,
              (SELECT COUNT(*) FROM quotes WHERE customer_id=? AND deleted_at IS NULL AND status='待回复') AS quote_pending,
              (SELECT COUNT(*) FROM shipments WHERE customer_id=? AND deleted_at IS NULL) AS shipment_count,
              (SELECT COUNT(*) FROM shipments WHERE customer_id=? AND deleted_at IS NULL AND status IN ('已订舱','已放舱','已开船')) AS shipment_active,
              (SELECT COALESCE(SUM(container_qty),0) FROM shipments WHERE customer_id=? AND deleted_at IS NULL) AS container_total,
              (SELECT COALESCE(SUM(gp_amount),0) FROM shipments WHERE customer_id=? AND deleted_at IS NULL) AS gp_total
        """,
        (cid,) * 7,
    ).fetchone()
    return {
        "ok": True,
        "customer": serialize_customer(customer, ctx.user),
        "followups": [dict(r) for r in followups],
        "stage_history": [dict(r) for r in stages],
        "transfers": [dict(r) for r in transfers],
        "tasks": [dict(r) for r in tasks],
        "logs": [{**dict(r), "detail": json.loads(r["detail"]) if r["detail"] else {}} for r in logs],
        "quotes": [dict(r) for r in quotes],
        "shipments": [dict(r) for r in shipments],
        "trade_summary": {k: (round(trade[k], 2) if isinstance(trade[k], float) else trade[k]) for k in trade.keys()},
        "record_summary": {k: record[k] for k in record.keys()},
        "available_owners": available_owners,
    }


@route("PUT", r"/api/customers/(?P<customer_id>\d+)", description="编辑客户")
def update_customer(ctx, customer_id):
    cid = int(customer_id)
    row = get_customer(ctx.conn, ctx.user, cid)
    if not can_edit_customer(ctx.user, row):
        raise ApiError("当前业务账户未被授予“编辑客户”权限", 403, "permission_denied")
    old = dict(row)
    d = ctx.json_body()
    if "owner_id" in d and d.get("owner_id") and int(d["owner_id"]) != row["owner_id"]:
        raise ApiError("变更负责人请使用“转交客户”功能，系统会保留完整的转交记录")
    fields = _customer_fields(d, partial=True, existing={**old, "profile": json_loads(old.get("profile_json"), {})})
    old_stage = row["stage"]
    old_status = (old.get("cooperation_status") or "未合作")
    ctx.conn.execute(
        """UPDATE customers SET company_name=?, customer_type=?, contact_name=?, position=?, phone=?, wechat=?,
                  email=?, website=?, city=?, source=?, level=?, cooperation_status=?, stage=?, coop_health=?,
                  profile_json=?, next_follow_at=?, remark=?, carriers=?,
                  monthly_volume=?, volume_unit=?, monthly_gp=?, currency=?, incoterms=?, payment_term=?,
                  credit_days=?, value_services=?, updated_at=?
           WHERE id=?""",
        (
            fields["company_name"], fields["customer_type"], fields["contact_name"], fields["position"],
            fields["phone"], fields["wechat"], fields["email"], fields["website"], fields["city"],
            fields["source"], fields["level"], fields["cooperation_status"], fields["stage"],
            fields["coop_health"], json.dumps(fields["profile"], ensure_ascii=False, sort_keys=True),
            fields["next_follow_at"], fields["remark"],
            fields["carriers"], fields["monthly_volume"], fields["volume_unit"], fields["monthly_gp"],
            fields["currency"], fields["incoterms"], fields["payment_term"], fields["credit_days"],
            fields["value_services"],
            now().strftime("%Y-%m-%d %H:%M:%S"), cid,
        ),
    )
    changes = {}
    for key, new_value in fields.items():
        if key == "profile":
            before = json_loads(old.get("profile_json"), {})
            if before != new_value:
                changes["profile"] = {"from": before, "to": new_value}
            continue
        old_value = old.get(key)
        if str(old_value or "") != str(new_value or ""):
            changes[key] = {"from": old_value, "to": new_value}
    if changes:
        audit(ctx.conn, ctx.user.id, "update_customer", "customer", cid, changes, ctx.ip)
    if old_status != fields["cooperation_status"]:
        audit(ctx.conn, ctx.user.id, "cooperation_status_change", "customer", cid,
              {"from": old_status, "to": fields["cooperation_status"]}, ctx.ip)
    if old_stage != fields["stage"]:
        ctx.conn.execute(
            "INSERT INTO stage_history(customer_id,from_stage,to_stage,operator_id,changed_at) VALUES (?,?,?,?,?)",
            (cid, old_stage, fields["stage"], ctx.user.id, now().strftime("%Y-%m-%d %H:%M:%S")),
        )
        audit(ctx.conn, ctx.user.id, "stage_change", "customer", cid,
              {"from": old_stage, "to": fields["stage"]}, ctx.ip)
    return {"ok": True, "message": "客户信息已保存", "stage_changed": old_stage != fields["stage"]}


@route("POST", r"/api/customers/(?P<customer_id>\d+)/stage", description="变更客户开发阶段")
def change_stage(ctx, customer_id):
    cid = int(customer_id)
    row = get_customer(ctx.conn, ctx.user, cid)
    if not can_edit_customer(ctx.user, row):
        raise ApiError("当前业务账户未被授予“编辑客户”权限", 403, "permission_denied")
    d = ctx.json_body()
    new_stage = stage(d.get("stage"))
    if new_stage == row["stage"]:
        raise ApiError("客户当前已处于该阶段")
    ts = now().strftime("%Y-%m-%d %H:%M:%S")
    # 阶段与合作状态是一体的：推进到「试单中」及之后，客户自然变成已合作
    new_status = STAGE_GROUP[new_stage]
    old_status = row["cooperation_status"]
    ctx.conn.execute(
        "UPDATE customers SET stage=?, cooperation_status=?, coop_health=?, updated_at=? WHERE id=?",
        (new_stage, new_status, (row["coop_health"] or "正常") if new_status == "已合作" else "", ts, cid),
    )
    ctx.conn.execute(
        "INSERT INTO stage_history(customer_id,from_stage,to_stage,operator_id,changed_at) VALUES (?,?,?,?,?)",
        (cid, row["stage"], new_stage, ctx.user.id, ts),
    )
    audit(ctx.conn, ctx.user.id, "stage_change", "customer", cid,
          {"from": row["stage"], "to": new_stage}, ctx.ip)
    if old_status != new_status:
        audit(ctx.conn, ctx.user.id, "cooperation_status_change", "customer", cid,
              {"from": old_status, "to": new_status}, ctx.ip)
    message = f"阶段已更新为「{new_stage}」"
    if old_status != new_status:
        message += f"，合作状态同步为「{new_status}」"
    return {"ok": True, "message": message, "stage": new_stage, "cooperation_status": new_status}


@route("DELETE", r"/api/customers/(?P<customer_id>\d+)", description="删除客户（软删除）")
def delete_customer(ctx, customer_id):
    cid = int(customer_id)
    row = get_customer(ctx.conn, ctx.user, cid)
    if not can_delete_customer(ctx.user, row):
        raise ApiError("当前账号未被授予“删除客户”权限", 403, "forbidden")
    ts = now().strftime("%Y-%m-%d %H:%M:%S")
    ctx.conn.execute("UPDATE customers SET deleted_at=?, deleted_by=? WHERE id=?", (ts, ctx.user.id, cid))
    ctx.conn.execute("UPDATE tasks SET deleted_at=? WHERE customer_id=? AND deleted_at IS NULL", (ts, cid))
    audit(ctx.conn, ctx.user.id, "delete_customer", "customer", cid,
          {"company": row["company_name"]}, ctx.ip)
    return {"ok": True, "message": "客户已移入回收站，可在系统设置中恢复"}


@route("GET", r"/api/customers/deleted", roles=("admin",), description="已删除客户列表")
def list_deleted_customers(ctx):
    page, page_size = validate_page(ctx.query.get("page"), ctx.query.get("page_size"))
    ctx.query["search"] = ctx.query.get("search", "")
    where_sql, params = _build_filters(ctx, ctx.user, include_deleted=True, extra_where="c.deleted_at IS NOT NULL")
    total = ctx.conn.execute(f"SELECT COUNT(*) FROM customers c WHERE {where_sql}", params).fetchone()[0]
    rows = ctx.conn.execute(
        f"{CUSTOMER_SELECT} WHERE {where_sql} ORDER BY c.deleted_at DESC LIMIT ? OFFSET ?",
        params + [page_size, (page - 1) * page_size],
    ).fetchall()
    return {
        "ok": True,
        "customers": [serialize_customer(r, ctx.user) for r in rows],
        "pagination": {"page": page, "page_size": page_size, "total": total,
                       "pages": max(1, (total + page_size - 1) // page_size)},
    }


@route("POST", r"/api/customers/(?P<customer_id>\d+)/restore", roles=("admin",), description="恢复已删除客户")
def restore_customer(ctx, customer_id):
    cid = int(customer_id)
    row = ctx.conn.execute("SELECT * FROM customers WHERE id=? AND deleted_at IS NOT NULL", (cid,)).fetchone()
    if not row:
        raise ApiError("待恢复的客户不存在", 404)
    ctx.conn.execute("UPDATE customers SET deleted_at=NULL, deleted_by=NULL WHERE id=?", (cid,))
    # Tasks were soft-deleted together with the customer; restore the ones that
    # were removed by this same delete operation.
    ctx.conn.execute(
        "UPDATE tasks SET deleted_at=NULL WHERE customer_id=? AND deleted_at=?",
        (cid, row["deleted_at"]),
    )
    audit(ctx.conn, ctx.user.id, "restore_customer", "customer", cid,
          {"company": row["company_name"]}, ctx.ip)
    return {"ok": True, "message": "客户及其关联任务已恢复"}


# --------------------------------------------------------------------------
# Transfer / assignment / reclaim
# --------------------------------------------------------------------------

def _transfer_one(conn, principal: Principal, customer, to_owner, reason, at, action_label="transfer_customer"):
    if customer["owner_id"] == to_owner["id"]:
        raise ApiError("客户负责人没有变化")
    team_id = to_owner["team_id"]
    conn.execute(
        "UPDATE customers SET owner_id=?, team_id=?, updated_at=? WHERE id=?",
        (to_owner["id"], team_id, at, customer["id"]),
    )
    conn.execute(
        """INSERT INTO customer_transfers(customer_id,from_owner_id,to_owner_id,operator_id,reason,transferred_at)
           VALUES (?,?,?,?,?,?)""",
        (customer["id"], customer["owner_id"], to_owner["id"], principal.id, reason, at),
    )
    audit(conn, principal.id, action_label, "customer", customer["id"],
          {"from_owner": customer["owner_name"], "to_owner": to_owner["name"], "reason": reason}, "")


@route("POST", r"/api/customers/(?P<customer_id>\d+)/transfer", description="转交/分配客户")
def transfer_customer(ctx, customer_id):
    cid = int(customer_id)
    row = get_customer(ctx.conn, ctx.user, cid)
    d = ctx.json_body()
    to_owner_id = d.get("to_owner_id")
    if not to_owner_id:
        raise ApiError("请选择转交后的负责人")
    to_owner = ensure_owner_allowed(ctx.conn, ctx.user, to_owner_id)
    if not can_transfer_customer(ctx.user, row, to_owner):
        raise ApiError("只有管理员可以转交客户", 403, "forbidden")
    reason = text(d.get("reason"), "转交原因", max_len=500)
    ts = now().strftime("%Y-%m-%d %H:%M:%S")
    _transfer_one(ctx.conn, ctx.user, row, to_owner, reason, ts)
    return {"ok": True, "message": f"客户已转交给 {to_owner['name']}，历史跟进与转交记录已保留"}


@route("POST", r"/api/customers/reclaim", roles=("admin",), description="离职账户客户回收")
def reclaim_customers(ctx):
    d = ctx.json_body()
    from_user_id = d.get("from_user_id")
    to_owner_id = d.get("to_owner_id")
    if not from_user_id or not to_owner_id:
        raise ApiError("请选择原负责人和接收负责人")
    from_user = ctx.conn.execute("SELECT * FROM users WHERE id=?", (int(from_user_id),)).fetchone()
    if not from_user:
        raise ApiError("原负责人不存在")
    to_owner = ensure_owner_allowed(ctx.conn, ctx.user, to_owner_id)
    reason = text(d.get("reason"), "回收原因", max_len=500) or "离职账户客户回收"
    team_sql, team_params = customer_scope(ctx.user, "c")
    rows = ctx.conn.execute(
        f"{CUSTOMER_SELECT} WHERE c.deleted_at IS NULL AND c.owner_id=? AND {team_sql}",
        [int(from_user_id)] + team_params,
    ).fetchall()
    if not rows:
        return {"ok": True, "count": 0, "message": "该账号名下没有可回收的客户"}
    ts = now().strftime("%Y-%m-%d %H:%M:%S")
    transferred = 0
    for row in rows:
        if row["owner_id"] == to_owner["id"]:
            continue
        _transfer_one(ctx.conn, ctx.user, row, to_owner, reason, ts, action_label="reclaim_customer")
        transferred += 1
    audit(ctx.conn, ctx.user.id, "reclaim_customers", "user", int(from_user_id),
          {"from_user": from_user["name"], "to_owner": to_owner["name"], "count": transferred, "reason": reason}, ctx.ip)
    return {
        "ok": True,
        "count": transferred,
        "message": f"已回收 {transferred} 个客户并转交给 {to_owner['name']}，历史记录完整保留",
    }


# --------------------------------------------------------------------------
# Follow-ups
# --------------------------------------------------------------------------

def serialize_followup(row):
    return {
        "id": row["id"],
        "customer_id": row["customer_id"],
        "customer_name": row["company_name"],
        "customer_type": row["customer_type"],
        "customer_stage": row["customer_stage"],
        "cooperation_status": row["cooperation_status"] if "cooperation_status" in row.keys() else "",
        "user_id": row["user_id"],
        "user_name": row["user_name"],
        "kind": row["kind"] if "kind" in row.keys() else "开发",
        "follow_time": row["follow_time"],
        "method": row["method"],
        "content": row["content"],
        "feedback": row["feedback"],
        "result": row["result"],
        "objection": row["objection"] if "objection" in row.keys() else "",
        "next_plan": row["next_plan"],
        "next_follow_at": row["next_follow_at"],
        "created_at": row["created_at"],
    }


@route("GET", r"/api/followups", description="跟进记录列表")
def list_followups(ctx):
    page, page_size = validate_page(ctx.query.get("page"), ctx.query.get("page_size"))
    scope_sql, scope_params = customer_scope(ctx.user, "c")
    where = ["c.deleted_at IS NULL", scope_sql]
    params = list(scope_params)
    q = ctx.query
    if q.get("search"):
        like = safe_like(text(q.get("search"), "搜索", max_len=100))
        where.append("(c.company_name LIKE ? ESCAPE '\\' OR f.content LIKE ? ESCAPE '\\' OR f.result LIKE ? ESCAPE '\\')")
        params += [like, like, like]
    if q.get("customer_id"):
        where.append("f.customer_id=?")
        params.append(int_arg(q.get("customer_id"), 0, minimum=0, maximum=10**9))
    if q.get("user_id"):
        where.append("f.user_id=?")
        params.append(int_arg(q.get("user_id"), 0, minimum=0, maximum=10**9))
    if q.get("method"):
        where.append("f.method=?")
        params.append(follow_method(q.get("method")))
    if q.get("kind"):
        where.append("f.kind=?")
        params.append(followup_kind(q.get("kind")))
    start = parse_dt(q.get("from"), "开始日期", date_only_time="00:00:00")
    end = parse_dt(q.get("to"), "结束日期", date_only_time="23:59:59")
    if start:
        where.append("f.follow_time>=?")
        params.append(start.strftime("%Y-%m-%d %H:%M:%S"))
    if end:
        where.append("f.follow_time<=?")
        params.append(end.strftime("%Y-%m-%d %H:%M:%S"))
    where_sql = " AND ".join(where)
    total = ctx.conn.execute(
        f"SELECT COUNT(*) FROM followups f JOIN customers c ON c.id=f.customer_id WHERE {where_sql}", params
    ).fetchone()[0]
    rows = ctx.conn.execute(
        f"""SELECT f.*, c.company_name, c.customer_type, c.stage AS customer_stage,
                   c.cooperation_status, u.name AS user_name
            FROM followups f JOIN customers c ON c.id=f.customer_id LEFT JOIN users u ON u.id=f.user_id
            WHERE {where_sql} ORDER BY f.follow_time DESC, f.id DESC LIMIT ? OFFSET ?""",
        params + [page_size, (page - 1) * page_size],
    ).fetchall()
    month_start = now().strftime("%Y-%m-01 00:00:00")
    today_start = now().strftime("%Y-%m-%d 00:00:00")
    summary = ctx.conn.execute(
        f"""SELECT COUNT(*) AS total,
                   SUM(CASE WHEN f.follow_time>=? THEN 1 ELSE 0 END) AS month_count,
                   SUM(CASE WHEN f.follow_time>=? THEN 1 ELSE 0 END) AS today_count,
                   SUM(CASE WHEN f.kind='开发' THEN 1 ELSE 0 END) AS dev_count,
                   SUM(CASE WHEN f.kind='合作' THEN 1 ELSE 0 END) AS coop_count
            FROM followups f JOIN customers c ON c.id=f.customer_id WHERE {where_sql}""",
        [month_start, today_start] + params,
    ).fetchone()
    return {
        "ok": True,
        "followups": [serialize_followup(r) for r in rows],
        "pagination": {"page": page, "page_size": page_size, "total": total,
                       "pages": max(1, (total + page_size - 1) // page_size)},
        "summary": {k: (summary[k] or 0) for k in summary.keys()},
    }


@route("POST", r"/api/customers/(?P<customer_id>\d+)/followups", description="新增跟进记录")
def create_followup(ctx, customer_id):
    cid = int(customer_id)
    customer = get_customer(ctx.conn, ctx.user, cid)
    require_permission(ctx.user, "customer_followup", "当前业务账户未被授予“新增跟进”权限")
    d = ctx.json_body()
    # 记录类型跟着客户状态走：未合作记开发过程，已合作记合作情况；
    # 也允许显式指定，但要与客户当前状态一致，避免两套记录混在一起。
    kind = followup_kind(d.get("kind") or ("合作" if customer["cooperation_status"] == "已合作" else "开发"))
    if kind != ("合作" if customer["cooperation_status"] == "已合作" else "开发"):
        raise ApiError(
            f"该客户当前是「{customer['cooperation_status']}」状态，"
            f"只能记录{'合作情况' if customer['cooperation_status'] == '已合作' else '开发过程'}"
        )
    method = follow_method(d.get("method"))
    content = text(d.get("content"), "记录内容", required=True, max_len=5000)
    feedback = text(d.get("feedback"), "客户反馈", max_len=5000)
    result = text(d.get("result"), "结果", max_len=1000)
    objection = text(d.get("objection"), "卡点/异议", max_len=2000)
    next_plan = text(d.get("next_plan"), "下一步计划", max_len=2000)
    follow_time = parse_dt(d.get("follow_time"), "记录时间") or now()
    if follow_time > now() + timedelta(minutes=10):
        raise ApiError("记录时间不能晚于当前时间")
    next_follow_at = parse_dt(d.get("next_follow_at"), "下次跟进时间")
    ts = now().strftime("%Y-%m-%d %H:%M:%S")
    fid = ctx.conn.execute(
        """INSERT INTO followups(customer_id,user_id,kind,follow_time,method,content,feedback,result,
                                 objection,next_plan,next_follow_at,created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
        (cid, ctx.user.id, kind, follow_time.strftime("%Y-%m-%d %H:%M:%S"), method, content, feedback, result,
         objection, next_plan, next_follow_at.strftime("%Y-%m-%d %H:%M:%S") if next_follow_at else None, ts),
    ).lastrowid
    # Last follow-up only moves forward; historical/backdated records never
    # rewrite the customer's "most recent contact" timestamp incorrectly.
    current_last = customer["last_follow_at"]
    if not current_last or follow_time.strftime("%Y-%m-%d %H:%M:%S") > current_last:
        ctx.conn.execute("UPDATE customers SET last_follow_at=? WHERE id=?",
                         (follow_time.strftime("%Y-%m-%d %H:%M:%S"), cid))
    if next_follow_at:
        ctx.conn.execute("UPDATE customers SET next_follow_at=? WHERE id=?",
                         (next_follow_at.strftime("%Y-%m-%d %H:%M:%S"), cid))
    ctx.conn.execute("UPDATE customers SET updated_at=? WHERE id=?", (ts, cid))
    stage_changed = False
    new_stage = d.get("stage")
    if new_stage:
        new_stage = stage(new_stage)
        if new_stage != customer["stage"]:
            # 阶段与状态联动：推进到合作阶段时，状态自动变为已合作
            new_status = STAGE_GROUP[new_stage]
            ctx.conn.execute(
                "UPDATE customers SET stage=?, cooperation_status=? WHERE id=?",
                (new_stage, new_status, cid),
            )
            if customer["cooperation_status"] != new_status:
                audit(ctx.conn, ctx.user.id, "cooperation_status_change", "customer", cid,
                      {"from": customer["cooperation_status"], "to": new_status}, ctx.ip)
            ctx.conn.execute(
                "INSERT INTO stage_history(customer_id,from_stage,to_stage,operator_id,changed_at) VALUES (?,?,?,?,?)",
                (cid, customer["stage"], new_stage, ctx.user.id, ts),
            )
            audit(ctx.conn, ctx.user.id, "stage_change", "customer", cid,
                  {"from": customer["stage"], "to": new_stage}, ctx.ip)
            stage_changed = True
    audit(ctx.conn, ctx.user.id, "create_followup", "customer", cid,
          {"kind": kind, "method": method, "follow_time": follow_time.strftime("%Y-%m-%d %H:%M:%S"),
           "content": content[:60]}, ctx.ip)
    return {
        "ok": True,
        "id": fid,
        "kind": kind,
        "message": ("合作情况已记录" if kind == "合作" else "开发过程已记录"),
        "last_follow_at": follow_time.strftime("%Y-%m-%d %H:%M:%S"),
        "next_follow_at": next_follow_at.strftime("%Y-%m-%d %H:%M:%S") if next_follow_at else customer["next_follow_at"],
        "stage_changed": stage_changed,
    }


@route("GET", r"/api/customers/(?P<customer_id>\d+)/followups", description="指定客户的跟进记录")
def customer_followups(ctx, customer_id):
    cid = int(customer_id)
    get_customer(ctx.conn, ctx.user, cid)
    page, page_size = validate_page(ctx.query.get("page"), ctx.query.get("page_size"))
    total = ctx.conn.execute("SELECT COUNT(*) FROM followups WHERE customer_id=?", (cid,)).fetchone()[0]
    rows = ctx.conn.execute(
        """SELECT f.*, u.name AS user_name FROM followups f LEFT JOIN users u ON u.id=f.user_id
           WHERE f.customer_id=? ORDER BY f.follow_time DESC, f.id DESC LIMIT ? OFFSET ?""",
        (cid, page_size, (page - 1) * page_size),
    ).fetchall()
    return {
        "ok": True,
        "followups": [dict(r) for r in rows],
        "pagination": {"page": page, "page_size": page_size, "total": total,
                       "pages": max(1, (total + page_size - 1) // page_size)},
    }
