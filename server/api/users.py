"""账号（管理员 / 业务账户）、业务权限配置与团队管理。

管理员是本模块的唯一操作者：可新增、编辑、停用、删除账号，重置密码，
配置业务账户在本人数据范围内可执行的操作；业务账户无法访问本模块。
"""
from __future__ import annotations

import json
import re

from ..config import BUSINESS_PERMISSIONS, BUSINESS_PERMISSION_KEYS, ROLE_LABELS, now
from ..database import audit
from ..permissions import Principal, require_admin
from ..routing import route
from ..security import hash_password
from ..utils import ApiError, int_arg, text, valid_email

USERNAME_RE = re.compile(r"^[a-zA-Z0-9_]{3,32}$")
VALID_ROLES = ("admin", "staff")


def _stored_permissions(row) -> dict:
    raw = row["permissions"] if "permissions" in row.keys() else "{}"
    try:
        stored = json.loads(raw or "{}")
    except Exception:
        stored = {}
    if not isinstance(stored, dict):
        stored = {}
    from ..config import DEFAULT_BUSINESS_PERMISSIONS

    return {key: bool(stored.get(key, default)) for key, default in DEFAULT_BUSINESS_PERMISSIONS.items()}


def _serialize_permissions(row) -> dict:
    if row["role"] == "admin":
        return {key: True for key in BUSINESS_PERMISSION_KEYS}
    return _stored_permissions(row)


def _serialize_user(row):
    return {
        "id": row["id"],
        "username": row["username"],
        "name": row["name"],
        "role": row["role"],
        "role_label": ROLE_LABELS[row["role"]],
        "team_id": row["team_id"],
        "team_name": row["team_name"],
        "phone": row["phone"],
        "email": row["email"],
        "status": row["status"],
        "created_at": row["created_at"],
        "last_login_at": row["last_login_at"],
        "permissions": _serialize_permissions(row),
        "permission_count": sum(1 for v in _serialize_permissions(row).values() if v),
        "customer_count": row["customer_count"] if "customer_count" in row.keys() else None,
    }


def _user_query(where="1=1", params=None):
    return (
        f"""SELECT u.*, t.name AS team_name,
                   (SELECT COUNT(*) FROM customers c WHERE c.owner_id=u.id AND c.deleted_at IS NULL) AS customer_count
            FROM users u LEFT JOIN teams t ON t.id=u.team_id
            WHERE u.deleted_at IS NULL AND {where}
            ORDER BY CASE u.role WHEN 'admin' THEN 0 ELSE 1 END, u.id""",
        params or [],
    )


def _validate_team(ctx, team_id, role):
    if not team_id:
        return None
    row = ctx.conn.execute("SELECT id FROM teams WHERE id=? AND deleted_at IS NULL", (int(team_id),)).fetchone()
    if not row:
        raise ApiError("所属团队不存在")
    return int(team_id)


def _active_admin_count(ctx, exclude_id=None):
    sql = "SELECT COUNT(*) FROM users WHERE role='admin' AND status='active' AND deleted_at IS NULL"
    if exclude_id:
        return ctx.conn.execute(sql + " AND id<>?", (exclude_id,)).fetchone()[0]
    return ctx.conn.execute(sql).fetchone()[0]


def _parse_permissions(payload, existing: dict | None = None) -> dict:
    """Validate and merge a partial permission payload."""
    base = dict(existing or {})
    if payload is None:
        return {key: bool(base.get(key, False)) for key in BUSINESS_PERMISSION_KEYS}
    if not isinstance(payload, dict):
        raise ApiError("权限配置格式不正确")
    unknown = [key for key in payload.keys() if key not in BUSINESS_PERMISSION_KEYS]
    if unknown:
        raise ApiError(f"未知的权限项：{', '.join(unknown[:3])}")
    merged = {key: bool(base.get(key, False)) for key in BUSINESS_PERMISSION_KEYS}
    for key in BUSINESS_PERMISSION_KEYS:
        if key in payload:
            merged[key] = bool(payload[key])
    return merged


@route("GET", r"/api/users", roles=("admin",), description="账号列表")
def list_users(ctx):
    search = text(ctx.query.get("search"), "搜索", max_len=80)
    team_id = ctx.query.get("team_id")
    role = ctx.query.get("role")
    status = ctx.query.get("status")
    where = ["1=1"]
    params = []
    if search:
        like = f"%{search}%"
        where.append("(u.name LIKE ? OR u.username LIKE ? OR u.phone LIKE ? OR u.email LIKE ?)")
        params += [like, like, like, like]
    if team_id:
        where.append("u.team_id=?")
        params.append(int_arg(team_id, 0, minimum=0, maximum=10**9))
    if role in VALID_ROLES:
        where.append("u.role=?")
        params.append(role)
    if status in ("active", "disabled"):
        where.append("u.status=?")
        params.append(status)
    sql, p = _user_query(" AND ".join(where), params)
    rows = ctx.conn.execute(sql, p).fetchall()
    return {
        "ok": True,
        "users": [_serialize_user(r) for r in rows],
        "permission_items": BUSINESS_PERMISSIONS,
    }


@route("POST", r"/api/users", roles=("admin",), description="新增账号")
def create_user(ctx):
    d = ctx.json_body()
    username = text(d.get("username"), "登录账号", required=True, max_len=32).lower()
    if not USERNAME_RE.match(username):
        raise ApiError("登录账号需为 3-32 位字母、数字或下划线")
    if ctx.conn.execute("SELECT 1 FROM users WHERE username=?", (username,)).fetchone():
        raise ApiError("登录账号已存在")
    name = text(d.get("name"), "姓名", required=True, max_len=50)
    role = text(d.get("role"), "账号类型", required=True)
    if role not in VALID_ROLES:
        raise ApiError("账号类型只能是管理员或业务账户")
    password = str(d.get("password") or "")
    if len(password) < 8:
        raise ApiError("初始密码至少需要 8 个字符")
    team_id = _validate_team(ctx, d.get("team_id"), role)
    phone = text(d.get("phone"), "手机号", max_len=30)
    email = text(d.get("email"), "邮箱", max_len=120)
    if email and not valid_email(email):
        raise ApiError("邮箱格式不正确")
    status = d.get("status") or "active"
    if status not in ("active", "disabled"):
        raise ApiError("账号状态不正确")
    permissions = {}
    if role == "staff":
        from ..config import DEFAULT_BUSINESS_PERMISSIONS

        permissions = _parse_permissions(d.get("permissions"), DEFAULT_BUSINESS_PERMISSIONS)
    ts = now().strftime("%Y-%m-%d %H:%M:%S")
    uid = ctx.conn.execute(
        """INSERT INTO users(username,password_hash,name,role,team_id,phone,email,permissions,status,created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (
            username,
            hash_password(password),
            name,
            role,
            team_id,
            phone,
            email,
            json.dumps(permissions, ensure_ascii=False, sort_keys=True),
            status,
            ts,
        ),
    ).lastrowid
    if role == "staff" and team_id:
        leader = ctx.conn.execute("SELECT leader_id FROM teams WHERE id=?", (team_id,)).fetchone()
        if leader and not leader["leader_id"]:
            ctx.conn.execute("UPDATE teams SET leader_id=? WHERE id=?", (uid, team_id))
    audit(
        ctx.conn,
        ctx.user.id,
        "create_user",
        "user",
        uid,
        {"username": username, "name": name, "role": role, "team_id": team_id, "permissions": permissions},
        ctx.ip,
    )
    return {"ok": True, "id": uid, "message": "账号已创建"}


@route("PUT", r"/api/users/(?P<user_id>\d+)", roles=("admin",), description="编辑账号")
def update_user(ctx, user_id):
    uid = int(user_id)
    row = ctx.conn.execute(
        "SELECT u.*, t.name AS team_name FROM users u LEFT JOIN teams t ON t.id=u.team_id WHERE u.id=? AND u.deleted_at IS NULL",
        (uid,),
    ).fetchone()
    if not row:
        raise ApiError("账号不存在", 404)
    d = ctx.json_body()
    name = text(d.get("name", row["name"]), "姓名", required=True, max_len=50)
    role = d.get("role", row["role"])
    if role not in VALID_ROLES:
        raise ApiError("账号类型只能是管理员或业务账户")
    status = d.get("status", row["status"])
    if status not in ("active", "disabled"):
        raise ApiError("账号状态不正确")
    if uid == ctx.user.id:
        if status != "active":
            raise ApiError("不能停用当前登录账号")
        if role != "admin":
            raise ApiError("不能修改当前登录账号的管理员角色")
    if row["role"] == "admin" and (role != "admin" or status != "active"):
        if _active_admin_count(ctx, exclude_id=uid) == 0:
            raise ApiError("系统必须保留至少一个启用状态的管理员")
    team_id = _validate_team(ctx, d.get("team_id", row["team_id"]), role)
    phone = text(d.get("phone", row["phone"]), "手机号", max_len=30)
    email = text(d.get("email", row["email"]), "邮箱", max_len=120)
    if email and not valid_email(email):
        raise ApiError("邮箱格式不正确")
    if role == "admin":
        permissions_json = "{}"
    elif "permissions" in d:
        permissions_json = json.dumps(
            _parse_permissions(d.get("permissions"), _stored_permissions(row)), ensure_ascii=False, sort_keys=True
        )
    else:
        permissions_json = row["permissions"] or "{}"
    old_team = row["team_id"]
    ctx.conn.execute(
        "UPDATE users SET name=?, role=?, team_id=?, phone=?, email=?, status=?, permissions=? WHERE id=?",
        (name, role, team_id, phone, email, status, permissions_json, uid),
    )
    if old_team != team_id:
        # 客户随负责人团队一起迁移，仅用于组织归属与统计分组。
        ctx.conn.execute("UPDATE customers SET team_id=? WHERE owner_id=? AND deleted_at IS NULL", (team_id, uid))
        ctx.conn.execute("UPDATE teams SET leader_id=NULL WHERE leader_id=? AND id<>?", (uid, team_id or 0))
        if role == "staff" and team_id:
            current = ctx.conn.execute("SELECT leader_id FROM teams WHERE id=?", (team_id,)).fetchone()
            if current and not current["leader_id"]:
                ctx.conn.execute("UPDATE teams SET leader_id=? WHERE id=?", (uid, team_id))
    if status == "disabled":
        ctx.conn.execute("DELETE FROM sessions WHERE user_id=?", (uid,))
    audit(
        ctx.conn,
        ctx.user.id,
        "update_user",
        "user",
        uid,
        {"name": name, "role": role, "team_id": team_id, "status": status, "permissions": permissions_json},
        ctx.ip,
    )
    return {"ok": True, "message": "账号信息已更新"}


@route("PUT", r"/api/users/(?P<user_id>\d+)/permissions", roles=("admin",), description="配置业务账户权限")
def update_permissions(ctx, user_id):
    uid = int(user_id)
    row = ctx.conn.execute("SELECT * FROM users WHERE id=? AND deleted_at IS NULL", (uid,)).fetchone()
    if not row:
        raise ApiError("账号不存在", 404)
    if row["role"] == "admin":
        raise ApiError("管理员拥有全部权限，无需配置")
    d = ctx.json_body()
    permissions = _parse_permissions(d.get("permissions"), _stored_permissions(row))
    ctx.conn.execute(
        "UPDATE users SET permissions=? WHERE id=?",
        (json.dumps(permissions, ensure_ascii=False, sort_keys=True), uid),
    )
    audit(ctx.conn, ctx.user.id, "update_user_permissions", "user", uid,
          {"username": row["username"], "permissions": permissions}, ctx.ip)
    return {"ok": True, "permissions": permissions, "message": "业务账户权限已更新"}


@route("DELETE", r"/api/users/(?P<user_id>\d+)", roles=("admin",), description="停用并删除账号")
def delete_user(ctx, user_id):
    uid = int(user_id)
    if uid == ctx.user.id:
        raise ApiError("不能删除当前登录账号")
    row = ctx.conn.execute("SELECT * FROM users WHERE id=? AND deleted_at IS NULL", (uid,)).fetchone()
    if not row:
        raise ApiError("账号不存在", 404)
    if row["role"] == "admin" and _active_admin_count(ctx, exclude_id=uid) == 0:
        raise ApiError("系统必须保留至少一个管理员")
    ts = now().strftime("%Y-%m-%d %H:%M:%S")
    ctx.conn.execute("UPDATE users SET status='disabled', deleted_at=? WHERE id=?", (ts, uid))
    ctx.conn.execute("UPDATE teams SET leader_id=NULL WHERE leader_id=?", (uid,))
    ctx.conn.execute("DELETE FROM sessions WHERE user_id=?", (uid,))
    audit(ctx.conn, ctx.user.id, "delete_user", "user", uid,
          {"name": row["name"], "role": row["role"]}, ctx.ip)
    return {"ok": True, "message": "账号已停用（历史客户与跟进记录仍保留，可在账号管理中回收客户）"}


@route("POST", r"/api/users/(?P<user_id>\d+)/reset-password", roles=("admin",), description="重置账号密码")
def reset_password(ctx, user_id):
    uid = int(user_id)
    row = ctx.conn.execute("SELECT * FROM users WHERE id=? AND deleted_at IS NULL", (uid,)).fetchone()
    if not row:
        raise ApiError("账号不存在", 404)
    password = str(ctx.json_body().get("password") or "")
    if len(password) < 8:
        raise ApiError("新密码至少需要 8 个字符")
    ctx.conn.execute("UPDATE users SET password_hash=? WHERE id=?", (hash_password(password), uid))
    ctx.conn.execute("DELETE FROM sessions WHERE user_id=?", (uid,))
    audit(ctx.conn, ctx.user.id, "reset_password", "user", uid,
          {"username": row["username"], "name": row["name"]}, ctx.ip)
    return {"ok": True, "message": "密码已重置，该账号需要重新登录"}


# --------------------------------------------------------------------------
# Teams（组织分组：只影响归属与统计，不产生跨账号的数据查看权限）
# --------------------------------------------------------------------------

def _serialize_team(row):
    return {
        "id": row["id"],
        "name": row["name"],
        "description": row["description"],
        "leader_id": row["leader_id"],
        "leader_name": row["leader_name"],
        "member_count": row["member_count"],
        "customer_count": row["customer_count"],
        "created_at": row["created_at"],
    }


@route("GET", r"/api/teams", description="团队列表")
def list_teams(ctx):
    if ctx.user.is_admin:
        where = "t.deleted_at IS NULL"
        params = []
    elif ctx.user.team_id:
        where = "t.deleted_at IS NULL AND t.id=?"
        params = [ctx.user.team_id]
    else:
        return {"ok": True, "teams": []}
    rows = ctx.conn.execute(
        f"""SELECT t.*, l.name AS leader_name,
                   (SELECT COUNT(*) FROM users u WHERE u.team_id=t.id AND u.deleted_at IS NULL AND u.status='active') AS member_count,
                   (SELECT COUNT(*) FROM customers c WHERE c.team_id=t.id AND c.deleted_at IS NULL) AS customer_count
            FROM teams t LEFT JOIN users l ON l.id=t.leader_id
            WHERE {where} ORDER BY t.id""",
        params,
    ).fetchall()
    return {"ok": True, "teams": [_serialize_team(r) for r in rows]}


@route("POST", r"/api/teams", roles=("admin",), description="新增团队")
def create_team(ctx):
    d = ctx.json_body()
    name = text(d.get("name"), "团队名称", required=True, max_len=50)
    if ctx.conn.execute("SELECT 1 FROM teams WHERE name=? AND deleted_at IS NULL", (name,)).fetchone():
        raise ApiError("团队名称已存在")
    description = text(d.get("description"), "团队说明", max_len=500)
    ts = now().strftime("%Y-%m-%d %H:%M:%S")
    tid = ctx.conn.execute(
        "INSERT INTO teams(name,description,created_at) VALUES (?,?,?)", (name, description, ts)
    ).lastrowid
    leader_id = d.get("leader_id")
    if leader_id:
        leader = ctx.conn.execute(
            "SELECT id FROM users WHERE id=? AND deleted_at IS NULL AND role='staff'", (int(leader_id),)
        ).fetchone()
        if not leader:
            raise ApiError("团队组长必须是业务账户")
        ctx.conn.execute("UPDATE teams SET leader_id=? WHERE id=?", (int(leader_id), tid))
        ctx.conn.execute("UPDATE users SET team_id=? WHERE id=?", (tid, int(leader_id)))
    audit(ctx.conn, ctx.user.id, "create_team", "team", tid, {"name": name}, ctx.ip)
    return {"ok": True, "id": tid, "message": "团队已创建"}


@route("PUT", r"/api/teams/(?P<team_id>\d+)", roles=("admin",), description="编辑团队")
def update_team(ctx, team_id):
    tid = int(team_id)
    row = ctx.conn.execute("SELECT * FROM teams WHERE id=? AND deleted_at IS NULL", (tid,)).fetchone()
    if not row:
        raise ApiError("团队不存在", 404)
    d = ctx.json_body()
    name = text(d.get("name", row["name"]), "团队名称", required=True, max_len=50)
    if ctx.conn.execute("SELECT 1 FROM teams WHERE name=? AND id<>? AND deleted_at IS NULL", (name, tid)).fetchone():
        raise ApiError("团队名称已存在")
    description = text(d.get("description", row["description"]), "团队说明", max_len=500)
    leader_id = d.get("leader_id", row["leader_id"])
    if leader_id in ("", None):
        leader_id = None
    else:
        leader_id = int(leader_id)
        leader = ctx.conn.execute(
            "SELECT id, team_id FROM users WHERE id=? AND deleted_at IS NULL AND status='active' AND role='staff'",
            (leader_id,),
        ).fetchone()
        if not leader:
            raise ApiError("团队组长必须是启用状态的业务账户")
        if leader["team_id"] != tid:
            raise ApiError("团队组长必须是本团队成员")
    ctx.conn.execute("UPDATE teams SET name=?, description=?, leader_id=? WHERE id=?", (name, description, leader_id, tid))
    audit(ctx.conn, ctx.user.id, "update_team", "team", tid, {"name": name}, ctx.ip)
    return {"ok": True, "message": "团队已更新"}


@route("DELETE", r"/api/teams/(?P<team_id>\d+)", roles=("admin",), description="删除团队")
def delete_team(ctx, team_id):
    tid = int(team_id)
    row = ctx.conn.execute("SELECT * FROM teams WHERE id=? AND deleted_at IS NULL", (tid,)).fetchone()
    if not row:
        raise ApiError("团队不存在", 404)
    members = ctx.conn.execute(
        "SELECT COUNT(*) FROM users WHERE team_id=? AND deleted_at IS NULL", (tid,)
    ).fetchone()[0]
    if members:
        raise ApiError("团队下还有成员，请先调整成员所属团队")
    customers = ctx.conn.execute(
        "SELECT COUNT(*) FROM customers WHERE team_id=? AND deleted_at IS NULL", (tid,)
    ).fetchone()[0]
    if customers:
        raise ApiError("团队下还有客户，请先转交客户")
    ts = now().strftime("%Y-%m-%d %H:%M:%S")
    ctx.conn.execute("UPDATE teams SET deleted_at=?, leader_id=NULL WHERE id=?", (ts, tid))
    audit(ctx.conn, ctx.user.id, "delete_team", "team", tid, {"name": row["name"]}, ctx.ip)
    return {"ok": True, "message": "团队已删除"}


@route("GET", r"/api/teams/(?P<team_id>\d+)/members", roles=("admin",), description="团队成员及客户开发情况")
def team_members(ctx, team_id):
    tid = int(team_id)
    team = ctx.conn.execute("SELECT * FROM teams WHERE id=? AND deleted_at IS NULL", (tid,)).fetchone()
    if not team:
        raise ApiError("团队不存在", 404)
    rows = ctx.conn.execute(
        """SELECT u.*, t.name AS team_name,
                  (SELECT COUNT(*) FROM customers c WHERE c.owner_id=u.id AND c.deleted_at IS NULL) AS customer_count,
                  (SELECT COUNT(*) FROM customers c WHERE c.owner_id=u.id AND c.deleted_at IS NULL AND c.customer_type='同行') AS peer_count,
                  (SELECT COUNT(*) FROM customers c WHERE c.owner_id=u.id AND c.deleted_at IS NULL AND c.customer_type='直客') AS direct_count,
                  (SELECT COUNT(*) FROM customers c WHERE c.owner_id=u.id AND c.deleted_at IS NULL AND c.stage='稳定合作') AS won_count,
                  (SELECT COUNT(*) FROM followups f JOIN customers c ON c.id=f.customer_id WHERE f.user_id=u.id AND c.deleted_at IS NULL AND f.follow_time>=?) AS followup_month,
                  (SELECT COUNT(*) FROM tasks tk WHERE tk.owner_id=u.id AND tk.deleted_at IS NULL AND tk.status='待处理') AS task_pending,
                  (SELECT COUNT(*) FROM tasks tk WHERE tk.owner_id=u.id AND tk.deleted_at IS NULL AND tk.status='待处理' AND substr(tk.due_at,1,10) < ?) AS task_overdue
           FROM users u LEFT JOIN teams t ON t.id=u.team_id
           WHERE u.team_id=? AND u.deleted_at IS NULL
           ORDER BY CASE u.role WHEN 'admin' THEN 0 ELSE 1 END, u.id""",
        (now().strftime("%Y-%m-01 00:00:00"), now().strftime("%Y-%m-%d"), tid),
    ).fetchall()
    month_start = now().strftime("%Y-%m-01 00:00:00")
    return {
        "ok": True,
        "team": dict(team),
        "members": [
            {
                "id": r["id"],
                "username": r["username"],
                "name": r["name"],
                "role": r["role"],
                "role_label": ROLE_LABELS[r["role"]],
                "status": r["status"],
                "phone": r["phone"],
                "email": r["email"],
                "customer_count": r["customer_count"],
                "peer_count": r["peer_count"],
                "direct_count": r["direct_count"],
                "won_count": r["won_count"],
                "followup_month": r["followup_month"],
                "task_pending": r["task_pending"],
                "task_overdue": r["task_overdue"],
                "permissions": _serialize_permissions(r),
                "is_leader": team["leader_id"] == r["id"],
                "last_login_at": r["last_login_at"],
            }
            for r in rows
        ],
        "month_start": month_start,
    }
