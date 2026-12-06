"""Server-side authorization for the two-account model.

系统只有两类账号：

* ``admin`` 管理员 —— 系统最高权限：全部客户、全部数据、账号与权限管理。
* ``staff`` 业务账户 —— 只能查看与操作 **本人负责** 的客户；其他业务账户的
  客户数据一律不可见、不可操作（列表 SQL 范围限制 + 单条记录二次校验）。

业务账户在“本人数据”范围内还能做哪些事，由管理员在账号管理中逐项配置
（见 ``config.BUSINESS_PERMISSIONS``）。管理员始终拥有全部权限。
"""
from __future__ import annotations

import json
import sqlite3

from .config import DEFAULT_BUSINESS_PERMISSIONS, ROLE_LABELS
from .utils import ApiError


class Principal:
    def __init__(self, user: sqlite3.Row):
        self.user = user

    @property
    def id(self) -> int:
        return self.user["id"]

    @property
    def role(self) -> str:
        return self.user["role"]

    @property
    def team_id(self):
        return self.user["team_id"]

    @property
    def name(self) -> str:
        return self.user["name"]

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"

    @property
    def is_staff(self) -> bool:
        return self.role == "staff"

    @property
    def permissions(self) -> dict:
        """Business permission flags.  Administrators implicitly have all."""
        if self.is_admin:
            return {key: True for key in DEFAULT_BUSINESS_PERMISSIONS}
        raw = self.user["permissions"] if "permissions" in self.user.keys() else "{}"
        try:
            stored = json.loads(raw or "{}")
        except Exception:
            stored = {}
        if not isinstance(stored, dict):
            stored = {}
        return {key: bool(stored.get(key, default)) for key, default in DEFAULT_BUSINESS_PERMISSIONS.items()}

    def has_perm(self, key: str) -> bool:
        if self.is_admin:
            return True
        return bool(self.permissions.get(key, False))

    def public(self) -> dict:
        return {
            "id": self.id,
            "username": self.user["username"],
            "name": self.name,
            "role": self.role,
            "role_label": ROLE_LABELS.get(self.role, self.role),
            "is_admin": self.is_admin,
            "team_id": self.team_id,
            "team_name": self.user["team_name"] if "team_name" in self.user.keys() else None,
            "phone": self.user["phone"],
            "email": self.user["email"],
            "permissions": self.permissions,
        }


def require_admin(principal: Principal):
    if not principal.is_admin:
        raise ApiError("只有管理员可以执行此操作", 403, "forbidden")


def require_permission(principal: Principal, key: str, label: str | None = None):
    """Raise 403 when a business account lacks the configured permission."""
    if not principal.has_perm(key):
        raise ApiError(
            label or "当前业务账户未被授予该操作权限，请联系管理员配置",
            403,
            "permission_denied",
        )


def customer_scope(principal: Principal, alias: str = "c") -> tuple[str, list]:
    """SQL fragment restricting customers to the caller's authority.

    管理员：1=1；业务账户：仅本人负责的客户。没有“团队可见”这层范围，
    业务账户无法通过任何筛选参数绕过。
    """
    if principal.is_admin:
        return "1=1", []
    return f"{alias}.owner_id = ?", [principal.id]


def customer_scope_no_alias(principal: Principal) -> tuple[str, list]:
    return customer_scope(principal, "customers")


def team_scope(principal: Principal, alias: str = "t") -> tuple[str, list]:
    if principal.is_admin:
        return "1=1", []
    if principal.team_id:
        return f"{alias}.id = ?", [principal.team_id]
    return "1=0", []


def task_scope(principal: Principal, alias: str = "t") -> tuple[str, list]:
    """任务同样严格按负责人隔离。"""
    if principal.is_admin:
        return "1=1", []
    return f"{alias}.owner_id = ?", [principal.id]


def visible_user_ids(principal: Principal) -> list[int] | None:
    """None means no restriction (admin)."""
    if principal.is_admin:
        return None
    return [principal.id]


def can_view_customer(principal: Principal, customer) -> bool:
    if principal.is_admin:
        return True
    return customer["owner_id"] == principal.id


def can_create_customer(principal: Principal) -> bool:
    return principal.has_perm("customer_create")


def can_edit_customer(principal: Principal, customer) -> bool:
    return can_view_customer(principal, customer) and principal.has_perm("customer_edit")


def can_delete_customer(principal: Principal, customer) -> bool:
    return can_view_customer(principal, customer) and principal.has_perm("customer_delete")


def can_transfer_customer(principal: Principal, customer, target_user=None) -> bool:
    """客户转交属于管理员专属能力，业务账户不可操作他人数据。"""
    return principal.is_admin


def can_manage_task(principal: Principal, task) -> bool:
    if principal.is_admin:
        return True
    return task["owner_id"] == principal.id


def assignable_users(conn: sqlite3.Connection, principal: Principal) -> list[sqlite3.Row]:
    """Active users the principal may choose as customer / task owners."""
    if principal.is_admin:
        return conn.execute(
            """SELECT u.*, t.name AS team_name FROM users u LEFT JOIN teams t ON t.id=u.team_id
               WHERE u.deleted_at IS NULL AND u.status='active'
               ORDER BY CASE u.role WHEN 'admin' THEN 0 ELSE 1 END, u.name"""
        ).fetchall()
    return conn.execute(
        """SELECT u.*, t.name AS team_name FROM users u LEFT JOIN teams t ON t.id=u.team_id
           WHERE u.id=? AND u.deleted_at IS NULL""",
        (principal.id,),
    ).fetchall()


def ensure_owner_allowed(conn: sqlite3.Connection, principal: Principal, owner_id: int) -> sqlite3.Row:
    owner_id = int(owner_id)
    allowed = {u["id"] for u in assignable_users(conn, principal)}
    if owner_id not in allowed:
        raise ApiError("无权将数据分配给该用户", 403, "forbidden")
    owner = conn.execute(
        "SELECT u.*, t.name AS team_name FROM users u LEFT JOIN teams t ON t.id=u.team_id WHERE u.id=? AND u.deleted_at IS NULL",
        (owner_id,),
    ).fetchone()
    if not owner or owner["status"] != "active":
        raise ApiError("负责人账号不存在或已停用", 400)
    return owner


def get_customer(conn: sqlite3.Connection, principal: Principal, customer_id: int, *, include_deleted=False) -> sqlite3.Row:
    row = conn.execute(
        """SELECT c.*, ow.name AS owner_name, ow.username AS owner_username, ow.role AS owner_role,
                  ow.team_id AS owner_team_id,
                  od.name AS original_developer_name, cr.name AS creator_name, t.name AS team_name,
                  db.name AS deleter_name
           FROM customers c
           LEFT JOIN users ow ON ow.id=c.owner_id
           LEFT JOIN users od ON od.id=c.original_developer_id
           LEFT JOIN users cr ON cr.id=c.created_by
           LEFT JOIN users db ON db.id=c.deleted_by
           LEFT JOIN teams t ON t.id=c.team_id
           WHERE c.id=?""",
        (customer_id,),
    ).fetchone()
    if not row:
        raise ApiError("客户不存在", 404, "not_found")
    if not include_deleted and row["deleted_at"]:
        raise ApiError("客户不存在或已删除", 404, "not_found")
    if not include_deleted and not can_view_customer(principal, row):
        raise ApiError("无权访问该客户：业务账户仅可查看本人负责的客户", 403, "forbidden")
    return row


def customer_permissions(principal: Principal, customer) -> dict:
    viewable = can_view_customer(principal, customer)
    return {
        "can_view": viewable,
        "can_edit": viewable and principal.has_perm("customer_edit"),
        "can_transfer": principal.is_admin,
        "can_delete": viewable and principal.has_perm("customer_delete"),
        "can_followup": viewable and principal.has_perm("customer_followup"),
    }
