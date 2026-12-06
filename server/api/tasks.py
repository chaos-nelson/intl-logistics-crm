"""Task management with the four standard task views and reminders.

任务严格按负责人隔离：业务账户只能看到并管理本人任务，管理员可管理全部任务。
"""
from __future__ import annotations

from ..config import now, today
from ..database import audit
from ..permissions import (
    assignable_users,
    can_manage_task,
    ensure_owner_allowed,
    get_customer,
    require_permission,
    task_scope,
)
from ..routing import route
from ..utils import ApiError, int_arg, parse_dt, safe_like, task_status, text, validate_page


def _serialize_task(row):
    due_today = (row["due_at"] or "")[:10] == today()
    overdue = row["status"] == "待处理" and (row["due_at"] or "")[:10] < today()
    return {
        "id": row["id"],
        "title": row["title"],
        "description": row["description"],
        "customer_id": row["customer_id"],
        "customer_name": row["company_name"],
        "customer_code": row["customer_code"],
        "owner_id": row["owner_id"],
        "owner_name": row["owner_name"],
        "created_by": row["created_by"],
        "creator_name": row["creator_name"],
        "due_at": row["due_at"],
        "status": row["status"],
        "completed_at": row["completed_at"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "is_overdue": overdue,
        "is_today": due_today and row["status"] == "待处理",
    }


TASK_SELECT = """
SELECT t.*, c.company_name, c.code AS customer_code,
       u.name AS owner_name, cr.name AS creator_name
FROM tasks t
LEFT JOIN customers c ON c.id=t.customer_id
LEFT JOIN users u ON u.id=t.owner_id
LEFT JOIN users cr ON cr.id=t.created_by
"""


def _scope_where(ctx, extra_status=None):
    scope, params = task_scope(ctx.user, "t")
    where = ["t.deleted_at IS NULL", scope]
    params = list(params)
    q = ctx.query
    if q.get("search"):
        like = safe_like(text(q.get("search"), "搜索", max_len=100))
        where.append("(t.title LIKE ? ESCAPE '\\' OR t.description LIKE ? ESCAPE '\\' OR c.company_name LIKE ? ESCAPE '\\')")
        params += [like, like, like]
    if q.get("owner_id"):
        where.append("t.owner_id=?")
        params.append(int_arg(q.get("owner_id"), 0, minimum=0, maximum=10**9))
    if q.get("customer_id"):
        where.append("t.customer_id=?")
        params.append(int_arg(q.get("customer_id"), 0, minimum=0, maximum=10**9))
    if q.get("status"):
        where.append("t.status=?")
        params.append(task_status(q.get("status")))
    if extra_status:
        where.append("t.status=?")
        params.append(extra_status)
    return " AND ".join(where), params


@route("GET", r"/api/tasks", description="任务列表")
def list_tasks(ctx):
    page, page_size = validate_page(ctx.query.get("page"), ctx.query.get("page_size"))
    view = ctx.query.get("view", "today")
    clauses, params = _scope_where(ctx)
    if view == "today":
        clauses += " AND t.status='待处理' AND substr(t.due_at,1,10)=?"
        params.append(today())
    elif view == "upcoming":
        clauses += " AND t.status='待处理' AND substr(t.due_at,1,10)>?"
        params.append(today())
    elif view == "overdue":
        clauses += " AND t.status='待处理' AND substr(t.due_at,1,10)<?"
        params.append(today())
    elif view == "completed":
        clauses += " AND t.status='已完成'"
    elif view == "cancelled":
        clauses += " AND t.status='已取消'"
    # 'all' intentionally has no extra condition.
    total = ctx.conn.execute(
        f"SELECT COUNT(*) FROM tasks t LEFT JOIN customers c ON c.id=t.customer_id WHERE {clauses}", params
    ).fetchone()[0]
    order = "t.completed_at DESC, t.id DESC" if view == "completed" else "t.due_at ASC, t.id DESC"
    rows = ctx.conn.execute(
        f"{TASK_SELECT} WHERE {clauses} ORDER BY {order} LIMIT ? OFFSET ?",
        params + [page_size, (page - 1) * page_size],
    ).fetchall()
    scope, scope_params = task_scope(ctx.user, "t")
    summary = ctx.conn.execute(
        f"""SELECT COUNT(*) AS total,
                   SUM(CASE WHEN t.status='待处理' AND substr(t.due_at,1,10)=? THEN 1 ELSE 0 END) AS today,
                   SUM(CASE WHEN t.status='待处理' AND substr(t.due_at,1,10)>? THEN 1 ELSE 0 END) AS upcoming,
                   SUM(CASE WHEN t.status='待处理' AND substr(t.due_at,1,10)<? THEN 1 ELSE 0 END) AS overdue,
                   SUM(CASE WHEN t.status='已完成' THEN 1 ELSE 0 END) AS completed,
                   SUM(CASE WHEN t.status='待处理' THEN 1 ELSE 0 END) AS pending
            FROM tasks t WHERE t.deleted_at IS NULL AND {scope}""",
        [today(), today(), today()] + scope_params,
    ).fetchone()
    return {
        "ok": True,
        "tasks": [_serialize_task(r) for r in rows],
        "view": view,
        "pagination": {"page": page, "page_size": page_size, "total": total,
                       "pages": max(1, (total + page_size - 1) // page_size)},
        "summary": {k: (summary[k] or 0) for k in summary.keys()},
    }


def _can_manage_task(conn, principal, task):
    return can_manage_task(principal, task)


def _owner_can_view_customer(conn, owner_id, customer):
    owner = conn.execute("SELECT * FROM users WHERE id=?", (owner_id,)).fetchone()
    if not owner:
        return False
    if owner["role"] == "admin":
        return True
    return customer["owner_id"] == owner["id"]


def _validate_task_customer(ctx, customer_id, owner_id):
    if not customer_id:
        return None
    customer = get_customer(ctx.conn, ctx.user, int(customer_id))
    if not _owner_can_view_customer(ctx.conn, owner_id, customer):
        raise ApiError("任务负责人无权访问关联客户，请调整负责人或客户")
    return customer


@route("POST", r"/api/tasks", description="新增任务")
def create_task(ctx):
    require_permission(ctx.user, "task_manage", "当前业务账户未被授予“任务管理”权限")
    d = ctx.json_body()
    title = text(d.get("title"), "任务名称", required=True, max_len=200)
    description = text(d.get("description"), "任务说明", max_len=2000)
    owner_id = d.get("owner_id") if ctx.user.is_admin else ctx.user.id
    owner_id = owner_id or ctx.user.id
    owner = ensure_owner_allowed(ctx.conn, ctx.user, owner_id)
    due_at = parse_dt(d.get("due_at"), "截止时间", required=True)
    customer_id = d.get("customer_id")
    if customer_id:
        _validate_task_customer(ctx, customer_id, owner["id"])
    ts = now().strftime("%Y-%m-%d %H:%M:%S")
    tid = ctx.conn.execute(
        """INSERT INTO tasks(title,description,customer_id,owner_id,created_by,due_at,status,created_at,updated_at)
           VALUES (?,?,?,?,?,?,?,?,?)""",
        (title, description, int(customer_id) if customer_id else None, owner["id"], ctx.user.id,
         due_at.strftime("%Y-%m-%d %H:%M:%S"), "待处理", ts, ts),
    ).lastrowid
    audit(ctx.conn, ctx.user.id, "create_task", "task", tid,
          {"title": title, "owner": owner["name"], "due_at": due_at.strftime("%Y-%m-%d %H:%M:%S")}, ctx.ip)
    return {"ok": True, "id": tid, "message": "任务已创建"}


@route("PUT", r"/api/tasks/(?P<task_id>\d+)", description="编辑任务")
def update_task(ctx, task_id):
    require_permission(ctx.user, "task_manage", "当前业务账户未被授予“任务管理”权限")
    tid = int(task_id)
    row = ctx.conn.execute("SELECT * FROM tasks WHERE id=? AND deleted_at IS NULL", (tid,)).fetchone()
    if not row:
        raise ApiError("任务不存在", 404)
    if not _can_manage_task(ctx.conn, ctx.user, row):
        raise ApiError("无权编辑该任务", 403, "forbidden")
    d = ctx.json_body()
    title = text(d.get("title", row["title"]), "任务名称", required=True, max_len=200)
    description = text(d.get("description", row["description"]), "任务说明", max_len=2000)
    owner_id = d.get("owner_id", row["owner_id"])
    owner = ensure_owner_allowed(ctx.conn, ctx.user, owner_id)
    due_at = parse_dt(d.get("due_at", row["due_at"]), "截止时间", required=True)
    status = d.get("status", row["status"])
    if status not in ("待处理", "已完成", "已取消"):
        raise ApiError("任务状态不正确")
    customer_id = d.get("customer_id", row["customer_id"])
    if customer_id in ("", None):
        customer_id = None
    if customer_id:
        _validate_task_customer(ctx, customer_id, owner["id"])
        customer_id = int(customer_id)
    ts = now().strftime("%Y-%m-%d %H:%M:%S")
    completed_at = row["completed_at"]
    if status == "已完成" and row["status"] != "已完成":
        completed_at = ts
    elif status != "已完成":
        completed_at = None
    ctx.conn.execute(
        """UPDATE tasks SET title=?, description=?, customer_id=?, owner_id=?, due_at=?, status=?, completed_at=?, updated_at=?
           WHERE id=?""",
        (title, description, customer_id, owner["id"], due_at.strftime("%Y-%m-%d %H:%M:%S"), status,
         completed_at, ts, tid),
    )
    action = "complete_task" if status == "已完成" and row["status"] != "已完成" else "update_task"
    audit(ctx.conn, ctx.user.id, action, "task", tid,
          {"title": title, "status": status, "owner": owner["name"]}, ctx.ip)
    return {"ok": True, "message": "任务已更新"}


@route("POST", r"/api/tasks/(?P<task_id>\d+)/complete", description="完成任务")
def complete_task(ctx, task_id):
    require_permission(ctx.user, "task_manage", "当前业务账户未被授予“任务管理”权限")
    tid = int(task_id)
    row = ctx.conn.execute("SELECT * FROM tasks WHERE id=? AND deleted_at IS NULL", (tid,)).fetchone()
    if not row:
        raise ApiError("任务不存在", 404)
    if not _can_manage_task(ctx.conn, ctx.user, row):
        raise ApiError("无权操作该任务", 403, "forbidden")
    ts = now().strftime("%Y-%m-%d %H:%M:%S")
    ctx.conn.execute("UPDATE tasks SET status='已完成', completed_at=?, updated_at=? WHERE id=?", (ts, ts, tid))
    audit(ctx.conn, ctx.user.id, "complete_task", "task", tid, {"title": row["title"]}, ctx.ip)
    return {"ok": True, "message": "任务已完成"}


@route("POST", r"/api/tasks/(?P<task_id>\d+)/reopen", description="重新打开任务")
def reopen_task(ctx, task_id):
    require_permission(ctx.user, "task_manage", "当前业务账户未被授予“任务管理”权限")
    tid = int(task_id)
    row = ctx.conn.execute("SELECT * FROM tasks WHERE id=? AND deleted_at IS NULL", (tid,)).fetchone()
    if not row:
        raise ApiError("任务不存在", 404)
    if not _can_manage_task(ctx.conn, ctx.user, row):
        raise ApiError("无权操作该任务", 403, "forbidden")
    ts = now().strftime("%Y-%m-%d %H:%M:%S")
    ctx.conn.execute("UPDATE tasks SET status='待处理', completed_at=NULL, updated_at=? WHERE id=?", (ts, tid))
    audit(ctx.conn, ctx.user.id, "reopen_task", "task", tid, {"title": row["title"]}, ctx.ip)
    return {"ok": True, "message": "任务已重新打开"}


@route("DELETE", r"/api/tasks/(?P<task_id>\d+)", description="删除任务")
def delete_task(ctx, task_id):
    require_permission(ctx.user, "task_manage", "当前业务账户未被授予“任务管理”权限")
    tid = int(task_id)
    row = ctx.conn.execute("SELECT * FROM tasks WHERE id=? AND deleted_at IS NULL", (tid,)).fetchone()
    if not row:
        raise ApiError("任务不存在", 404)
    if not _can_manage_task(ctx.conn, ctx.user, row):
        raise ApiError("无权删除该任务", 403, "forbidden")
    ts = now().strftime("%Y-%m-%d %H:%M:%S")
    ctx.conn.execute("UPDATE tasks SET deleted_at=? WHERE id=?", (ts, tid))
    audit(ctx.conn, ctx.user.id, "delete_task", "task", tid, {"title": row["title"]}, ctx.ip)
    return {"ok": True, "message": "任务已删除"}
