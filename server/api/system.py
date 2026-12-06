"""Dashboard aggregates, audit logs, import history, sources and recycle-bin support."""
from __future__ import annotations

import json

from ..config import CLOSED_STAGES, STAGES, now, today
from ..database import audit
from ..permissions import Principal, customer_scope, task_scope
from ..routing import route
from ..utils import ApiError, parse_dt, text, validate_page

DASHBOARD_TASK_SELECT = """
SELECT t.*, c.company_name, c.code AS customer_code, u.name AS owner_name
FROM tasks t
LEFT JOIN customers c ON c.id=t.customer_id
LEFT JOIN users u ON u.id=t.owner_id
"""


@route("GET", r"/api/dashboard", description="工作台数据")
def dashboard(ctx):
    p = ctx.user
    if p.is_admin:
        c_scope, c_params = "1=1", []
        t_scope, t_params = "1=1", []
        follow_user_clause, follow_params = "1=1", []
        scope_label = "全公司"
    else:
        c_scope, c_params = "c.owner_id=?", [p.id]
        t_scope, t_params = "t.owner_id=?", [p.id]
        follow_user_clause, follow_params = "f.user_id=?", [p.id]
        scope_label = "我的客户"
    month_start = now().strftime("%Y-%m-01 00:00:00")
    today_s = today()
    closed = ",".join(["?"] * len(CLOSED_STAGES))
    cust = ctx.conn.execute(
        f"""SELECT COUNT(*) AS total,
                   SUM(CASE WHEN customer_type='同行' THEN 1 ELSE 0 END) AS peer,
                   SUM(CASE WHEN customer_type='直客' THEN 1 ELSE 0 END) AS direct,
                   SUM(CASE WHEN cooperation_status='已合作' THEN 1 ELSE 0 END) AS cooperating,
                   SUM(CASE WHEN cooperation_status='未合作' THEN 1 ELSE 0 END) AS developing,
                   SUM(CASE WHEN substr(created_at,1,7)=? THEN 1 ELSE 0 END) AS month_new,
                   SUM(CASE WHEN stage='稳定合作' THEN 1 ELSE 0 END) AS won,
                   SUM(CASE WHEN stage='试单中' THEN 1 ELSE 0 END) AS trialing,
                   SUM(CASE WHEN stage='已报价' THEN 1 ELSE 0 END) AS quoting,
                   SUM(CASE WHEN coop_health IN ('预警','流失风险') THEN 1 ELSE 0 END) AS at_risk,
                   SUM(CASE WHEN volume_unit='TEU' THEN monthly_volume ELSE 0 END) AS volume_total,
                   SUM(CASE WHEN currency='USD' THEN monthly_gp ELSE 0 END) AS gp_total,
                   SUM(CASE WHEN next_follow_at IS NOT NULL AND substr(next_follow_at,1,10)>=? AND stage NOT IN ({closed}) THEN 1 ELSE 0 END) AS pending,
                   SUM(CASE WHEN next_follow_at IS NOT NULL AND substr(next_follow_at,1,10)<? AND stage NOT IN ({closed}) THEN 1 ELSE 0 END) AS overdue
            FROM customers c WHERE c.deleted_at IS NULL AND {c_scope}""",
        [now().strftime("%Y-%m"), today_s] + list(CLOSED_STAGES) + [today_s] + list(CLOSED_STAGES) + c_params,
    ).fetchone()
    follow_month = ctx.conn.execute(
        f"""SELECT COUNT(*) FROM followups f JOIN customers c ON c.id=f.customer_id
            WHERE c.deleted_at IS NULL AND f.follow_time>=? AND {follow_user_clause}""",
        [month_start] + follow_params,
    ).fetchone()[0]
    follow_today = ctx.conn.execute(
        f"""SELECT COUNT(*) FROM followups f JOIN customers c ON c.id=f.customer_id
            WHERE c.deleted_at IS NULL AND f.follow_time>=? AND {follow_user_clause}""",
        [today_s + " 00:00:00"] + follow_params,
    ).fetchone()[0]
    stage_rows = ctx.conn.execute(
        f"""SELECT stage, COUNT(*) AS n FROM customers c
            WHERE c.deleted_at IS NULL AND {c_scope} GROUP BY stage""",
        c_params,
    ).fetchall()
    stage_counts_map = {r["stage"]: r["n"] for r in stage_rows}
    task_counts = ctx.conn.execute(
        f"""SELECT
              SUM(CASE WHEN status='待处理' AND substr(due_at,1,10)=? THEN 1 ELSE 0 END) AS today,
              SUM(CASE WHEN status='待处理' AND substr(due_at,1,10)>? THEN 1 ELSE 0 END) AS upcoming,
              SUM(CASE WHEN status='待处理' AND substr(due_at,1,10)<? THEN 1 ELSE 0 END) AS overdue,
              SUM(CASE WHEN status='已完成' THEN 1 ELSE 0 END) AS completed,
              SUM(CASE WHEN status='待处理' THEN 1 ELSE 0 END) AS pending
            FROM tasks t WHERE t.deleted_at IS NULL AND {t_scope}""",
        [today_s, today_s, today_s] + t_params,
    ).fetchone()
    today_tasks = ctx.conn.execute(
        f"""{DASHBOARD_TASK_SELECT} WHERE t.deleted_at IS NULL AND t.status='待处理'
            AND substr(t.due_at,1,10)=? AND {t_scope} ORDER BY t.due_at ASC LIMIT 6""",
        [today_s] + t_params,
    ).fetchall()
    overdue_tasks = ctx.conn.execute(
        f"""{DASHBOARD_TASK_SELECT} WHERE t.deleted_at IS NULL AND t.status='待处理'
            AND substr(t.due_at,1,10)<? AND {t_scope} ORDER BY t.due_at ASC LIMIT 6""",
        [today_s] + t_params,
    ).fetchall()
    upcoming_tasks = ctx.conn.execute(
        f"""{DASHBOARD_TASK_SELECT} WHERE t.deleted_at IS NULL AND t.status='待处理'
            AND substr(t.due_at,1,10)>? AND {t_scope} ORDER BY t.due_at ASC LIMIT 6""",
        [today_s] + t_params,
    ).fetchall()
    recent_followups = ctx.conn.execute(
        f"""SELECT f.*, c.company_name, c.id AS customer_id, c.cooperation_status, u.name AS user_name
            FROM followups f JOIN customers c ON c.id=f.customer_id LEFT JOIN users u ON u.id=f.user_id
            WHERE c.deleted_at IS NULL AND {c_scope} ORDER BY f.follow_time DESC LIMIT 5""",
        c_params,
    ).fetchall()
    due_customers = ctx.conn.execute(
        f"""SELECT c.id, c.code, c.company_name, c.customer_type, c.cooperation_status, c.coop_health,
                   c.monthly_volume, c.volume_unit, c.stage, c.next_follow_at,
                   c.owner_id, u.name AS owner_name
            FROM customers c LEFT JOIN users u ON u.id=c.owner_id
            WHERE c.deleted_at IS NULL AND c.next_follow_at IS NOT NULL
              AND c.stage NOT IN ({closed}) AND {c_scope}
            ORDER BY c.next_follow_at ASC LIMIT 6""",
        list(CLOSED_STAGES) + c_params,
    ).fetchall()
    recent_customers = ctx.conn.execute(
        f"""SELECT c.id, c.code, c.company_name, c.customer_type, c.cooperation_status, c.source, c.stage, c.created_at, c.owner_id, u.name AS owner_name
            FROM customers c LEFT JOIN users u ON u.id=c.owner_id
            WHERE c.deleted_at IS NULL AND {c_scope} ORDER BY c.created_at DESC LIMIT 5""",
        c_params,
    ).fetchall()
    team_summary = None
    team_breakdown = []
    if p.is_admin:
        ts = today_s
        m = now().strftime("%Y-%m-01 00:00:00")
        company = ctx.conn.execute(
            """SELECT (SELECT COUNT(*) FROM customers WHERE deleted_at IS NULL) AS customers,
                      (SELECT COUNT(*) FROM customers WHERE deleted_at IS NULL AND created_at>=?) AS month_new,
                      (SELECT COUNT(*) FROM customers WHERE deleted_at IS NULL AND next_follow_at IS NOT NULL AND substr(next_follow_at,1,10)<? AND stage NOT IN (?,?)) AS overdue,
                      (SELECT COUNT(*) FROM users WHERE deleted_at IS NULL AND status='active') AS members,
                      (SELECT COUNT(*) FROM tasks WHERE deleted_at IS NULL AND status='待处理' AND substr(due_at,1,10)=?) AS today_tasks,
                      (SELECT COUNT(*) FROM tasks WHERE deleted_at IS NULL AND status='待处理' AND substr(due_at,1,10)<?) AS overdue_tasks,
                      (SELECT COUNT(*) FROM followups f JOIN customers c ON c.id=f.customer_id WHERE c.deleted_at IS NULL AND f.follow_time>=?) AS month_followups""",
            (m, ts, *CLOSED_STAGES, ts, ts, m),
        ).fetchone()
        team_summary = {**dict(company), "team_name": "全公司"}
        team_rows = ctx.conn.execute(
            """SELECT t.id, t.name,
                      (SELECT COUNT(*) FROM users u WHERE u.team_id=t.id AND u.deleted_at IS NULL AND u.status='active') AS members,
                      (SELECT COUNT(*) FROM customers c WHERE c.team_id=t.id AND c.deleted_at IS NULL) AS customers,
                      (SELECT COUNT(*) FROM customers c WHERE c.team_id=t.id AND c.deleted_at IS NULL AND c.cooperation_status='已合作') AS cooperating,
                      (SELECT COUNT(*) FROM tasks tk JOIN users u ON u.id=tk.owner_id WHERE u.team_id=t.id AND tk.deleted_at IS NULL AND tk.status='待处理' AND substr(tk.due_at,1,10)<?) AS overdue_tasks
               FROM teams t WHERE t.deleted_at IS NULL ORDER BY t.id""",
            (ts,),
        ).fetchall()
        team_breakdown = [dict(r) for r in team_rows]
    return {
        "ok": True,
        "scope_label": scope_label,
        "server_time": now().strftime("%Y-%m-%d %H:%M:%S"),
        "weekday": ["周一", "周二", "周三", "周四", "周五", "周六", "周日"][now().weekday()],
        "customer_summary": {k: (cust[k] or 0) for k in cust.keys()},
        "followup_summary": {"month": follow_month, "today": follow_today},
        "task_summary": {k: (task_counts[k] or 0) for k in task_counts.keys()},
        "stage_counts": [{"stage": s, "count": stage_counts_map.get(s, 0)} for s in STAGES],
        "today_tasks": [dict(r) for r in today_tasks],
        "overdue_tasks": [dict(r) for r in overdue_tasks],
        "upcoming_tasks": [dict(r) for r in upcoming_tasks],
        "recent_followups": [dict(r) for r in recent_followups],
        "due_customers": [dict(r) for r in due_customers],
        "recent_customers": [dict(r) for r in recent_customers],
        "team_summary": team_summary,
        "team_breakdown": team_breakdown,
    }


@route("GET", r"/api/logs", roles=("admin",), description="操作日志")
def list_logs(ctx):
    page, page_size = validate_page(ctx.query.get("page"), ctx.query.get("page_size"))
    where = ["1=1"]
    params = []
    q = ctx.query
    if q.get("action"):
        where.append("a.action=?")
        params.append(text(q.get("action"), "操作类型", max_len=50))
    if q.get("entity_type"):
        where.append("a.entity_type=?")
        params.append(text(q.get("entity_type"), "对象类型", max_len=50))
    if q.get("actor_id"):
        where.append("a.actor_id=?")
        params.append(int(q.get("actor_id")))
    if q.get("search"):
        like = f"%{q.get('search')}%"
        where.append("(u.name LIKE ? OR a.detail LIKE ?)")
        params += [like, like]
    start = parse_dt(q.get("from"), "开始日期", date_only_time="00:00:00")
    end = parse_dt(q.get("to"), "结束日期", date_only_time="23:59:59")
    if start:
        where.append("a.created_at>=?")
        params.append(start.strftime("%Y-%m-%d %H:%M:%S"))
    if end:
        where.append("a.created_at<=?")
        params.append(end.strftime("%Y-%m-%d %H:%M:%S"))
    where_sql = " AND ".join(where)
    total = ctx.conn.execute(
        f"SELECT COUNT(*) FROM audit_logs a LEFT JOIN users u ON u.id=a.actor_id WHERE {where_sql}", params
    ).fetchone()[0]
    rows = ctx.conn.execute(
        f"""SELECT a.*, u.name AS actor_name, u.role AS actor_role FROM audit_logs a
            LEFT JOIN users u ON u.id=a.actor_id WHERE {where_sql}
            ORDER BY a.created_at DESC, a.id DESC LIMIT ? OFFSET ?""",
        params + [page_size, (page - 1) * page_size],
    ).fetchall()
    actions = [r["action"] for r in ctx.conn.execute("SELECT DISTINCT action FROM audit_logs ORDER BY action").fetchall()]
    return {
        "ok": True,
        "logs": [
            {
                **dict(r),
                "detail": json.loads(r["detail"]) if r["detail"] else {},
                "role_label": {"admin": "管理员", "staff": "业务账户"}.get(r["actor_role"], ""),
            }
            for r in rows
        ],
        "actions": actions,
        "pagination": {"page": page, "page_size": page_size, "total": total,
                       "pages": max(1, (total + page_size - 1) // page_size)},
    }


@route("GET", r"/api/imports", roles=("admin",), description="导入记录")
def list_imports(ctx):
    page, page_size = validate_page(ctx.query.get("page"), ctx.query.get("page_size"))
    total = ctx.conn.execute("SELECT COUNT(*) FROM imports WHERE status='committed'").fetchone()[0]
    rows = ctx.conn.execute(
        """SELECT i.*, u.name AS user_name FROM imports i LEFT JOIN users u ON u.id=i.user_id
           WHERE i.status='committed' ORDER BY i.created_at DESC LIMIT ? OFFSET ?""",
        (page_size, (page - 1) * page_size),
    ).fetchall()
    return {
        "ok": True,
        "imports": [
            {
                **dict(r),
                "detail": json.loads(r["detail"]) if r["detail"] else {},
            }
            for r in rows
        ],
        "pagination": {"page": page, "page_size": page_size, "total": total,
                       "pages": max(1, (total + page_size - 1) // page_size)},
    }


@route("GET", r"/api/sources", description="客户来源列表")
def list_sources(ctx):
    rows = ctx.conn.execute("SELECT * FROM sources ORDER BY active DESC, sort_order, id").fetchall()
    return {"ok": True, "sources": [dict(r) for r in rows]}


@route("POST", r"/api/sources", roles=("admin",), description="新增客户来源")
def create_source(ctx):
    d = ctx.json_body()
    name = text(d.get("name"), "来源名称", required=True, max_len=50)
    if ctx.conn.execute("SELECT 1 FROM sources WHERE name=?", (name,)).fetchone():
        raise ApiError("来源名称已存在")
    ts = now().strftime("%Y-%m-%d %H:%M:%S")
    sort_order = int(d.get("sort_order") or 0)
    sid = ctx.conn.execute(
        "INSERT INTO sources(name,active,sort_order,created_at) VALUES (?,1,?,?)",
        (name, sort_order, ts),
    ).lastrowid
    audit(ctx.conn, ctx.user.id, "create_source", "source", sid, {"name": name}, ctx.ip)
    return {"ok": True, "id": sid, "message": "客户来源已添加"}


@route("PUT", r"/api/sources/(?P<source_id>\d+)", roles=("admin",), description="编辑客户来源")
def update_source(ctx, source_id):
    sid = int(source_id)
    row = ctx.conn.execute("SELECT * FROM sources WHERE id=?", (sid,)).fetchone()
    if not row:
        raise ApiError("客户来源不存在", 404)
    d = ctx.json_body()
    name = text(d.get("name", row["name"]), "来源名称", required=True, max_len=50)
    if ctx.conn.execute("SELECT 1 FROM sources WHERE name=? AND id<>?", (name, sid)).fetchone():
        raise ApiError("来源名称已存在")
    active = 1 if d.get("active", row["active"]) else 0
    sort_order = int(d.get("sort_order", row["sort_order"]) or 0)
    old_name = row["name"]
    ctx.conn.execute("UPDATE sources SET name=?, active=?, sort_order=? WHERE id=?", (name, active, sort_order, sid))
    if old_name != name:
        ctx.conn.execute("UPDATE customers SET source=? WHERE source=?", (name, old_name))
    audit(ctx.conn, ctx.user.id, "update_source", "source", sid,
          {"from": old_name, "to": name, "active": active}, ctx.ip)
    return {"ok": True, "message": "客户来源已更新"}


@route("DELETE", r"/api/sources/(?P<source_id>\d+)", roles=("admin",), description="删除客户来源")
def delete_source(ctx, source_id):
    sid = int(source_id)
    row = ctx.conn.execute("SELECT * FROM sources WHERE id=?", (sid,)).fetchone()
    if not row:
        raise ApiError("客户来源不存在", 404)
    used = ctx.conn.execute("SELECT COUNT(*) FROM customers WHERE source=? AND deleted_at IS NULL", (row["name"],)).fetchone()[0]
    if used:
        raise ApiError(f"该来源仍被 {used} 个客户使用，建议停用而不是删除")
    ctx.conn.execute("DELETE FROM sources WHERE id=?", (sid,))
    audit(ctx.conn, ctx.user.id, "delete_source", "source", sid, {"name": row["name"]}, ctx.ip)
    return {"ok": True, "message": "客户来源已删除"}
