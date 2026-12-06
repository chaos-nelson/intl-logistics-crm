"""Login, logout, current user, password and shared metadata endpoints."""
from __future__ import annotations

import time

from ..config import (
    ADMIN_ONLY_CAPABILITIES,
    APP_NAME,
    APP_VERSION,
    BUSINESS_PERMISSIONS,
    CARRIERS,
    CONTAINER_TYPES,
    CURRENCIES,
    COOP_HEALTH,
    COOP_HEALTH_COLORS,
    COOP_RESULTS,
    COOP_STAGES,
    COOPERATION_COLORS,
    COOPERATION_STATUSES,
    CUSTOMER_LEVELS,
    CUSTOMER_TYPES,
    DEFAULT_STAGE_BY_STATUS,
    DEV_RESULTS,
    DEV_STAGES,
    FOLLOW_METHODS,
    FOLLOWUP_KINDS,
    INCOTERMS,
    LANES,
    PAYMENT_TERMS,
    POD_OPTIONS,
    POL_OPTIONS,
    PROFILE_CUSTOM_LABEL_MAX,
    PROFILE_CUSTOM_LIMIT,
    PROFILE_CUSTOM_VALUE_MAX,
    PROFILE_FIELDS,
    PROFILE_HINTS,
    QUOTE_STATUSES,
    ROLES,
    ROLE_LABELS,
    SERVICE_MODES,
    SESSION_TTL_DAYS,
    SHIPMENT_STATUSES,
    STAGES,
    STAGE_COLORS,
    STAGE_GROUP,
    TASK_STATUSES,
    TYPE_COLORS,
    TYPE_HINTS,
    VALUE_SERVICES,
    VOLUME_UNITS,
    now,
)
from ..database import audit
from ..permissions import Principal, assignable_users, customer_scope, team_scope
from ..routing import route
from ..security import hash_password, hash_token, new_session_token, verify_password
from ..utils import ApiError, require, text

LOGIN_FAILURES: dict[str, list[float]] = {}
LOGIN_WINDOW = 300
LOGIN_MAX_FAILURES = 12


def _login_guard(ip: str):
    stamps = [t for t in LOGIN_FAILURES.get(ip, []) if time.time() - t < LOGIN_WINDOW]
    LOGIN_FAILURES[ip] = stamps
    if len(stamps) >= LOGIN_MAX_FAILURES:
        raise ApiError("登录尝试过于频繁，请 5 分钟后再试", 429, "rate_limited")


def _login_failed(ip: str):
    LOGIN_FAILURES.setdefault(ip, []).append(time.time())


@route("POST", r"/api/auth/login", public=True, description="用户登录")
def login(ctx):
    _login_guard(ctx.ip)
    data = ctx.json_body()
    username = text(data.get("username"), "用户名", required=True, max_len=50)
    password = str(data.get("password") or "")
    if not password:
        _login_failed(ctx.ip)
        raise ApiError("密码不能为空")
    row = ctx.conn.execute(
        """SELECT u.*, t.name AS team_name FROM users u LEFT JOIN teams t ON t.id=u.team_id
           WHERE u.username=? AND u.deleted_at IS NULL""",
        (username,),
    ).fetchone()
    if not row or not verify_password(password, row["password_hash"]):
        _login_failed(ctx.ip)
        raise ApiError("用户名或密码错误", 401, "invalid_credentials")
    if row["status"] != "active":
        _login_failed(ctx.ip)
        raise ApiError("该账号已停用，请联系管理员", 403, "account_disabled")
    LOGIN_FAILURES.pop(ctx.ip, None)
    token = new_session_token()
    expires = now()
    import datetime

    expires = expires + datetime.timedelta(days=SESSION_TTL_DAYS)
    ctx.conn.execute("DELETE FROM sessions WHERE expires_at < ?", (now().strftime("%Y-%m-%d %H:%M:%S"),))
    ctx.conn.execute(
        "INSERT INTO sessions(token_hash,user_id,created_at,expires_at,ip,user_agent) VALUES (?,?,?,?,?,?)",
        (
            hash_token(token),
            row["id"],
            now().strftime("%Y-%m-%d %H:%M:%S"),
            expires.strftime("%Y-%m-%d %H:%M:%S"),
            ctx.ip,
            ctx.handler.headers.get("User-Agent", "")[:300],
        ),
    )
    ctx.conn.execute("UPDATE users SET last_login_at=? WHERE id=?", (now().strftime("%Y-%m-%d %H:%M:%S"), row["id"]))
    ctx.conn.commit()
    ctx.set_cookie(token, SESSION_TTL_DAYS * 86400)
    principal = Principal(row)
    return {"ok": True, "user": principal.public(), "expires_at": expires.strftime("%Y-%m-%d %H:%M:%S")}


@route("POST", r"/api/auth/logout", description="退出登录")
def logout(ctx):
    token = getattr(ctx, "token", None)
    if token:
        ctx.conn.execute("DELETE FROM sessions WHERE token_hash=?", (hash_token(token),))
    ctx.clear_cookie()
    return {"ok": True}


@route("GET", r"/api/auth/me", description="当前登录用户")
def me(ctx):
    return {"ok": True, "user": ctx.user.public()}


@route("POST", r"/api/auth/password", description="修改自己的密码")
def change_password(ctx):
    data = ctx.json_body()
    old = str(data.get("old_password") or "")
    new = str(data.get("new_password") or "")
    if not verify_password(old, ctx.user.user["password_hash"]):
        raise ApiError("原密码不正确")
    if len(new) < 8:
        raise ApiError("新密码至少需要 8 个字符")
    if new == old:
        raise ApiError("新密码不能与原密码相同")
    ctx.conn.execute("UPDATE users SET password_hash=? WHERE id=?", (hash_password(new), ctx.user.id))
    # Keep the current session, invalidate the others.
    token = getattr(ctx, "token", None)
    if token:
        ctx.conn.execute("DELETE FROM sessions WHERE user_id=? AND token_hash<>?", (ctx.user.id, hash_token(token)))
    audit(ctx.conn, ctx.user.id, "change_password", "user", ctx.user.id, {"self": True}, ctx.ip)
    return {"ok": True, "message": "密码已更新"}


@route("GET", r"/api/health", public=True, description="健康检查")
def health(ctx):
    return {"ok": True, "app": APP_NAME, "version": APP_VERSION, "time": now().strftime("%Y-%m-%d %H:%M:%S")}


def build_meta(ctx, user):
    sources = [
        dict(r)
        for r in ctx.conn.execute(
            "SELECT id,name,active,sort_order FROM sources ORDER BY active DESC, sort_order, id"
        ).fetchall()
    ]
    teams_sql, params = team_scope(user, "t")
    teams = [
        dict(r)
        for r in ctx.conn.execute(
            f"""SELECT t.id, t.name, t.description, t.leader_id,
                       COALESCE((SELECT COUNT(*) FROM users u WHERE u.team_id=t.id AND u.deleted_at IS NULL AND u.status='active'),0) AS member_count
                FROM teams t WHERE t.deleted_at IS NULL AND {teams_sql} ORDER BY t.id""",
            params,
        ).fetchall()
    ]
    return {
        "app": APP_NAME,
        "version": APP_VERSION,
        "server_time": now().strftime("%Y-%m-%d %H:%M:%S"),
        "today": now().strftime("%Y-%m-%d"),
        "user": user.public(),
        "customer_types": CUSTOMER_TYPES,
        "type_colors": TYPE_COLORS,
        "type_hints": TYPE_HINTS,
        "customer_levels": CUSTOMER_LEVELS,
        "cooperation_statuses": COOPERATION_STATUSES,
        "cooperation_colors": COOPERATION_COLORS,
        "coop_health": COOP_HEALTH,
        "coop_health_colors": COOP_HEALTH_COLORS,
        "stages": STAGES,
        "dev_stages": DEV_STAGES,
        "coop_stages": COOP_STAGES,
        "stage_group": STAGE_GROUP,
        "stage_colors": STAGE_COLORS,
        "default_stage_by_status": DEFAULT_STAGE_BY_STATUS,
        "profile_fields": PROFILE_FIELDS,
        "profile_hints": PROFILE_HINTS,
        "profile_custom": {
            "key": "custom",
            "label": "自定义描述",
            "limit": PROFILE_CUSTOM_LIMIT,
            "label_max": PROFILE_CUSTOM_LABEL_MAX,
            "value_max": PROFILE_CUSTOM_VALUE_MAX,
        },
        "lanes": LANES,
        "service_modes": SERVICE_MODES,
        "container_types": CONTAINER_TYPES,
        "carriers": CARRIERS,
        "incoterms": INCOTERMS,
        "payment_terms": PAYMENT_TERMS,
        "volume_units": VOLUME_UNITS,
        "value_services": VALUE_SERVICES,
        "currencies": CURRENCIES,
        "quote_statuses": QUOTE_STATUSES,
        "shipment_statuses": SHIPMENT_STATUSES,
        "pol_options": POL_OPTIONS,
        "pod_options": POD_OPTIONS,
        "follow_methods": FOLLOW_METHODS,
        "followup_kinds": FOLLOWUP_KINDS,
        "dev_results": DEV_RESULTS,
        "coop_results": COOP_RESULTS,
        "task_statuses": TASK_STATUSES,
        "roles": [{"value": r, "label": ROLE_LABELS[r]} for r in ROLES],
        "sources": sources,
        "teams": teams,
        "permissions": {
            "is_admin": user.is_admin,
            "is_staff": user.is_staff,
            "can_manage_accounts": user.is_admin,
            "can_manage_teams": user.is_admin,
            "can_manage_sources": user.is_admin,
            "can_view_all_customers": user.is_admin,
            "can_view_audit_logs": user.is_admin,
            "can_view_customer": True,
            "can_create_customer": user.has_perm("customer_create"),
            "can_edit_customer": user.has_perm("customer_edit"),
            "can_delete_customer": user.has_perm("customer_delete"),
            "can_transfer": user.is_admin,
            "can_import": user.has_perm("customer_import"),
            "can_export": user.has_perm("customer_export"),
            "can_followup": user.has_perm("customer_followup"),
            "can_manage_tasks": user.has_perm("task_manage"),
            "can_view_reports": user.has_perm("report_view"),
            "permission_items": BUSINESS_PERMISSIONS,
        },
        "admin_capabilities": ADMIN_ONLY_CAPABILITIES,
    }


@route("GET", r"/api/meta", description="系统元数据")
def meta(ctx):
    return {"ok": True, **build_meta(ctx, ctx.user)}


@route("GET", r"/api/users/options", description="可分配用户选项")
def user_options(ctx):
    rows = assignable_users(ctx.conn, ctx.user)
    return {
        "ok": True,
        "users": [
            {
                "id": r["id"],
                "username": r["username"],
                "name": r["name"],
                "role": r["role"],
                "role_label": ROLE_LABELS[r["role"]],
                "team_id": r["team_id"],
                "team_name": r["team_name"],
                "status": r["status"],
            }
            for r in rows
        ],
    }


@route("GET", r"/api/public-config", public=True, description="公开的品牌与演示配置")
def public_config(ctx):
    """Only expose demo credentials when the instance is running in demo mode.

    The password actually stored in the database is verified first, so a
    migrated demo database keeps showing a credential that really works.
    """
    from ..config import (
        ADMIN_PASSWORD,
        ADMIN_USERNAME,
        DEMO_ADMIN_PASSWORD,
        DEMO_STAFF_PASSWORD,
        SEED_DEMO,
    )

    accounts = []
    if SEED_DEMO:
        # 含旧版三角色模型的口令：升级库的账号类型会迁移，但登录密码保持原样，
        # 因此这里以「数据库中真实校验通过」为准，避免登录页提示不可用的密码。
        candidates = [DEMO_ADMIN_PASSWORD, DEMO_STAFF_PASSWORD, "Sales@123", "Manager@123"]

        def demo_password(row, preferred):
            if not row:
                return preferred
            for candidate in [preferred] + candidates:
                if verify_password(candidate, row["password_hash"]):
                    return candidate
            return preferred

        admin_row = ctx.conn.execute(
            "SELECT * FROM users WHERE username=? AND deleted_at IS NULL", (ADMIN_USERNAME,)
        ).fetchone()
        staff_row = ctx.conn.execute(
            """SELECT * FROM users WHERE role='staff' AND deleted_at IS NULL AND status='active'
               ORDER BY id LIMIT 1"""
        ).fetchone()
        accounts.append(
            {
                "role": "管理员",
                "username": ADMIN_USERNAME,
                "password": demo_password(admin_row, ADMIN_PASSWORD),
                "scope": "全部客户 + 账号管理",
            }
        )
        if staff_row:
            accounts.append(
                {
                    "role": "业务账户",
                    "username": staff_row["username"],
                    "password": demo_password(staff_row, DEMO_STAFF_PASSWORD),
                    "scope": "仅本人负责客户",
                }
            )
    return {
        "ok": True,
        "app": APP_NAME,
        "version": APP_VERSION,
        "demo": SEED_DEMO,
        "demo_accounts": accounts,
    }
