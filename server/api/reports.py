"""Personal and company performance reports with one shared metric definition.

数据范围与账号模型一致：管理员可查看全公司并按团队 / 业务账户筛选；业务账户
只能看到本人一行的数据，接口不接受任何扩大范围的参数。
"""
from __future__ import annotations

from datetime import datetime, timedelta

from ..config import CLOSED_STAGES, FOLLOW_METHODS, ROLE_LABELS, STAGES, now, today
from ..permissions import require_permission
from ..routing import route
from ..utils import ApiError, int_arg, parse_dt

METRIC_NOTES = {
    "new_customers": "新增客户：创建时间落在所选日期范围内的客户（按当前负责人归属）",
    "followups": "有效跟进：跟进时间落在所选日期范围内的独立跟进记录条数，同一条记录不会重复计算",
    "pending": "待跟进：下次跟进时间在今天及以后，且阶段不是已流失/已终止（未合作客户排开发动作，已合作客户排合作回访）",
    "overdue": "逾期：下次跟进时间早于今天，且阶段不是已流失/已终止",
    "cooperating": "已合作：合作状态为已合作的客户（含试单中/稳定合作/暂停合作/已终止）",
    "developing": "未合作：合作状态为未合作的客户（待联系/已联系/需求确认/已报价/暂缓开发/已流失）",
    "at_risk": "合作预警：已合作客户中合作健康度为预警或流失风险的数量",
    "tasks": "任务：按任务创建时间统计，完成数取任务状态为已完成的数量；逾期为当前仍未处理且截止日期早于今天",
}


def _default_range():
    start = now().replace(day=1, hour=0, minute=0, second=0)
    return start, now().replace(hour=23, minute=59, second=59)


def _allowed_members(conn, principal, team_id, user_id):
    """Everyone who can own customer records in the report scope.

    Admins are included for the company-wide view because an admin may own
    customers created without an explicit owner; leaving them out would make
    the report total disagree with the customer list and dashboard.  Deleted
    users are retained as historical owners so their customers don't vanish
    from company totals.
    """
    params = []
    where = []
    if principal.is_admin:
        role_clause = "u.role IN ('admin','staff')"
        if team_id:
            where.append("u.team_id=?")
            params.append(team_id)
    else:
        role_clause = "u.role IN ('admin','staff')"
        where.append("u.id=?")
        params.append(principal.id)
    if user_id:
        where.append("u.id=?")
        params.append(user_id)
    where_sql = (" AND ".join(where) + " AND ") if where else ""
    rows = conn.execute(
        f"""SELECT u.*, t.name AS team_name FROM users u LEFT JOIN teams t ON t.id=u.team_id
            WHERE {where_sql}{role_clause} ORDER BY CASE u.role WHEN 'admin' THEN 0 ELSE 1 END, u.id""",
        params,
    ).fetchall()
    return rows


@route("GET", r"/api/reports", description="个人/团队数据报表")
def reports(ctx):
    require_permission(ctx.user, "report_view", "当前业务账户未被授予“查看报表”权限")
    q = ctx.query
    default_start, default_end = _default_range()
    start = parse_dt(q.get("from"), "开始日期", date_only_time="00:00:00") or default_start
    end = parse_dt(q.get("to"), "结束日期", date_only_time="23:59:59") or default_end
    if start > end:
        raise ApiError("开始日期不能晚于结束日期")
    team_id = q.get("team_id")
    if team_id:
        team_id = int_arg(team_id, 0, minimum=0, maximum=10**9)
        if not ctx.user.is_admin:
            raise ApiError("业务账户仅可查看本人数据，不支持按团队筛选", 403, "forbidden")
    user_id = q.get("user_id")
    if user_id:
        user_id = int_arg(user_id, 0, minimum=0, maximum=10**9)
        if not ctx.user.is_admin and user_id != ctx.user.id:
            raise ApiError("业务账户仅可查看本人数据", 403, "forbidden")
    elif not ctx.user.is_admin:
        user_id = ctx.user.id
    members = _allowed_members(ctx.conn, ctx.user, team_id, user_id)
    if not members:
        return {
            "ok": True,
            "rows": [],
            "summary": _empty_summary(),
            "trend": [],
            "stage_distribution": [],
            "method_distribution": [],
            "filters": {"from": start.strftime("%Y-%m-%d"), "to": end.strftime("%Y-%m-%d"),
                        "team_id": team_id, "user_id": user_id},
            "metric_notes": METRIC_NOTES,
        }
    member_ids = [m["id"] for m in members]
    marks = ",".join("?" * len(member_ids))
    start_s = start.strftime("%Y-%m-%d %H:%M:%S")
    end_s = end.strftime("%Y-%m-%d %H:%M:%S")
    today_s = today()
    closed = ",".join("?" * len(CLOSED_STAGES))
    rows = []
    for m in members:
        uid = m["id"]
        c = ctx.conn.execute(
            f"""SELECT COUNT(*) AS total,
                      SUM(CASE WHEN customer_type='同行' THEN 1 ELSE 0 END) AS peer,
                      SUM(CASE WHEN customer_type='直客' THEN 1 ELSE 0 END) AS direct,
                      SUM(CASE WHEN cooperation_status='已合作' THEN 1 ELSE 0 END) AS cooperating,
                      SUM(CASE WHEN cooperation_status='未合作' THEN 1 ELSE 0 END) AS developing,
                      SUM(CASE WHEN stage='稳定合作' THEN 1 ELSE 0 END) AS won,
                      SUM(CASE WHEN stage='试单中' THEN 1 ELSE 0 END) AS trialing,
                      SUM(CASE WHEN coop_health IN ('预警','流失风险') THEN 1 ELSE 0 END) AS at_risk,
                      SUM(CASE WHEN volume_unit='TEU' THEN monthly_volume ELSE 0 END) AS volume_total,
                      SUM(CASE WHEN currency='USD' THEN monthly_gp ELSE 0 END) AS gp_total,
                      SUM(CASE WHEN created_at>=? AND created_at<=? THEN 1 ELSE 0 END) AS new_customers,
                      SUM(CASE WHEN next_follow_at IS NOT NULL AND substr(next_follow_at,1,10)>=? AND stage NOT IN ({closed}) THEN 1 ELSE 0 END) AS pending,
                      SUM(CASE WHEN next_follow_at IS NOT NULL AND substr(next_follow_at,1,10)<? AND stage NOT IN ({closed}) THEN 1 ELSE 0 END) AS overdue
               FROM customers WHERE owner_id=? AND deleted_at IS NULL""",
            [start_s, end_s, today_s] + list(CLOSED_STAGES) + [today_s] + list(CLOSED_STAGES) + [uid],
        ).fetchone()
        follow = ctx.conn.execute(
            """SELECT COUNT(*) FROM followups f JOIN customers c ON c.id=f.customer_id
               WHERE f.user_id=? AND f.follow_time>=? AND f.follow_time<=? AND c.deleted_at IS NULL""",
            (uid, start_s, end_s),
        ).fetchone()[0]
        task = ctx.conn.execute(
            """SELECT COUNT(*) AS total,
                      SUM(CASE WHEN status='已完成' THEN 1 ELSE 0 END) AS done,
                      SUM(CASE WHEN status='待处理' AND substr(due_at,1,10)<? THEN 1 ELSE 0 END) AS overdue,
                      SUM(CASE WHEN status='待处理' THEN 1 ELSE 0 END) AS pending
               FROM tasks WHERE owner_id=? AND deleted_at IS NULL AND created_at>=? AND created_at<=?""",
            (today_s, uid, start_s, end_s),
        ).fetchone()
        task_total = task["total"] or 0
        task_done = task["done"] or 0
        rows.append(
            {
                "user_id": uid,
                "name": m["name"],
                "username": m["username"],
                "role": m["role"],
                "role_label": ROLE_LABELS[m["role"]],
                "team_id": m["team_id"],
                "team_name": m["team_name"],
                "status": m["status"],
                "customer_total": c["total"] or 0,
                "peer_count": c["peer"] or 0,
                "direct_count": c["direct"] or 0,
                "cooperating_count": c["cooperating"] or 0,
                "developing_count": c["developing"] or 0,
                "at_risk_count": c["at_risk"] or 0,
                "won_count": c["won"] or 0,
                "trialing_count": c["trialing"] or 0,
                "volume_total": c["volume_total"] or 0,
                "gp_total": c["gp_total"] or 0,
                "new_customers": c["new_customers"] or 0,
                "followup_count": follow,
                "pending_customers": c["pending"] or 0,
                "overdue_customers": c["overdue"] or 0,
                "task_total": task_total,
                "task_done": task_done,
                "task_pending": task["pending"] or 0,
                "task_overdue": task["overdue"] or 0,
                "task_completion_rate": round(task_done * 100 / task_total, 1) if task_total else 0,
            }
        )
    summary = _sum_rows(rows)
    # Daily / monthly trend, derived from the same rows and date scope.
    span_days = (end.date() - start.date()).days + 1
    monthly = span_days > 62
    trend = _trend(ctx, member_ids, start, end, monthly)
    stage_distribution = _stage_distribution(ctx, member_ids)
    method_distribution = _method_distribution(ctx, member_ids, start_s, end_s)
    team_name = None
    if team_id:
        team = ctx.conn.execute("SELECT name FROM teams WHERE id=?", (team_id,)).fetchone()
        team_name = team["name"] if team else None
    return {
        "ok": True,
        "rows": rows,
        "summary": summary,
        "trend": trend,
        "stage_distribution": stage_distribution,
        "method_distribution": method_distribution,
        "trend_granularity": "month" if monthly else "day",
        "team_name": team_name,
        "filters": {
            "from": start.strftime("%Y-%m-%d"),
            "to": end.strftime("%Y-%m-%d"),
            "team_id": team_id,
            "user_id": user_id,
        },
        "metric_notes": METRIC_NOTES,
    }


def _empty_summary():
    return {
        "customer_total": 0, "peer_count": 0, "direct_count": 0,
        "cooperating_count": 0, "developing_count": 0, "at_risk_count": 0,
        "won_count": 0, "trialing_count": 0, "volume_total": 0, "gp_total": 0,
        "new_customers": 0, "followup_count": 0, "pending_customers": 0,
        "overdue_customers": 0, "task_total": 0, "task_done": 0,
        "task_pending": 0, "task_overdue": 0, "task_completion_rate": 0,
    }


def _sum_rows(rows):
    s = _empty_summary()
    for r in rows:
        for key in s:
            if key != "task_completion_rate":
                s[key] += r[key]
    s["task_completion_rate"] = round(s["task_done"] * 100 / s["task_total"], 1) if s["task_total"] else 0
    return s


def _trend(ctx, member_ids, start, end, monthly):
    marks = ",".join("?" * len(member_ids))
    start_s = start.strftime("%Y-%m-%d %H:%M:%S")
    end_s = end.strftime("%Y-%m-%d %H:%M:%S")
    new_rows = ctx.conn.execute(
        f"""SELECT substr(created_at,1,{7 if monthly else 10}) AS bucket, COUNT(*) AS n
            FROM customers WHERE deleted_at IS NULL AND owner_id IN ({marks}) AND created_at>=? AND created_at<=?
            GROUP BY bucket""",
        member_ids + [start_s, end_s],
    ).fetchall()
    follow_rows = ctx.conn.execute(
        f"""SELECT substr(f.follow_time,1,{7 if monthly else 10}) AS bucket, COUNT(*) AS n
            FROM followups f JOIN customers c ON c.id=f.customer_id
            WHERE f.user_id IN ({marks}) AND f.follow_time>=? AND f.follow_time<=? AND c.deleted_at IS NULL
            GROUP BY bucket""",
        member_ids + [start_s, end_s],
    ).fetchall()
    new_map = {r["bucket"]: r["n"] for r in new_rows}
    follow_map = {r["bucket"]: r["n"] for r in follow_rows}
    buckets = []
    if monthly:
        cursor = datetime(start.year, start.month, 1)
        while cursor <= end:
            buckets.append(cursor.strftime("%Y-%m"))
            month = cursor.month + 1
            year = cursor.year + (1 if month > 12 else 0)
            cursor = datetime(year, 1 if month > 12 else month, 1)
    else:
        cursor = datetime(start.year, start.month, start.day)
        while cursor.date() <= end.date():
            buckets.append(cursor.strftime("%Y-%m-%d"))
            cursor += timedelta(days=1)
    return [
        {"bucket": b, "new_customers": new_map.get(b, 0), "followups": follow_map.get(b, 0)}
        for b in buckets
    ]


def _stage_distribution(ctx, member_ids):
    marks = ",".join("?" * len(member_ids))
    rows = ctx.conn.execute(
        f"SELECT stage, COUNT(*) AS n FROM customers WHERE deleted_at IS NULL AND owner_id IN ({marks}) GROUP BY stage",
        member_ids,
    ).fetchall()
    counts = {r["stage"]: r["n"] for r in rows}
    return [{"stage": s, "count": counts.get(s, 0)} for s in STAGES]


def _method_distribution(ctx, member_ids, start_s, end_s):
    marks = ",".join("?" * len(member_ids))
    rows = ctx.conn.execute(
        f"""SELECT method, COUNT(*) AS n FROM followups f JOIN customers c ON c.id=f.customer_id
            WHERE f.user_id IN ({marks}) AND f.follow_time>=? AND f.follow_time<=? AND c.deleted_at IS NULL
            GROUP BY method""",
        member_ids + [start_s, end_s],
    ).fetchall()
    counts = {r["method"]: r["n"] for r in rows}
    # 方式分布必须覆盖全部枚举值，且合计与有效跟进总数一致，
    # 否则页面上的饼图会和同一口径的跟进条数对不上。
    return [{"method": m, "count": counts.get(m, 0)} for m in FOLLOW_METHODS]
