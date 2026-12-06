"""SQLite persistence layer: schema, connection and first-run demo seed."""
from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timedelta
from pathlib import Path

from .config import (
    ADMIN_NAME,
    ADMIN_PASSWORD,
    ADMIN_USERNAME,
    CLOSED_STAGES,
    DATA_DIR,
    DB_PATH,
    DEMO_STAFF_PASSWORD,
    DEFAULT_SOURCES,
    PROFILE_CUSTOM_KEY,
    PROFILE_CUSTOM_LIMIT,
    PROFILE_FIELDS,
    PROFILE_LEGACY_LABELS,
    SEED_DEMO,
    days_ago,
    dt_str,
    now,
)
from .security import hash_password

SCHEMA = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS teams (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    leader_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    description TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    deleted_at TEXT
);

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    name TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('admin','staff')),
    team_id INTEGER REFERENCES teams(id) ON DELETE SET NULL,
    phone TEXT NOT NULL DEFAULT '',
    email TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','disabled')),
    permissions TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    last_login_at TEXT,
    deleted_at TEXT
);

CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    ip TEXT NOT NULL DEFAULT '',
    user_agent TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS customers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    company_name TEXT NOT NULL,
    customer_type TEXT NOT NULL CHECK (customer_type IN ('直客','同行')),
    contact_name TEXT NOT NULL DEFAULT '',
    position TEXT NOT NULL DEFAULT '',
    phone TEXT NOT NULL DEFAULT '',
    wechat TEXT NOT NULL DEFAULT '',
    email TEXT NOT NULL DEFAULT '',
    website TEXT NOT NULL DEFAULT '',
    city TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT '',
    level TEXT NOT NULL DEFAULT '普通' CHECK (level IN ('普通','重点')),
    -- 合作状态：未合作走开发过程，已合作走合作情况跟进
    cooperation_status TEXT NOT NULL DEFAULT '未合作' CHECK (cooperation_status IN ('未合作','已合作')),
    coop_health TEXT NOT NULL DEFAULT '',
    -- 客户画像：按客户性质存不同字段的 JSON（直客看货 / 同行看资源）
    profile_json TEXT NOT NULL DEFAULT '{}',
    -- 商务信息（报价与结算口径）
    carriers TEXT NOT NULL DEFAULT '',
    monthly_volume REAL NOT NULL DEFAULT 0,
    volume_unit TEXT NOT NULL DEFAULT 'TEU',
    monthly_gp REAL NOT NULL DEFAULT 0,
    currency TEXT NOT NULL DEFAULT 'USD',
    incoterms TEXT NOT NULL DEFAULT '',
    payment_term TEXT NOT NULL DEFAULT '',
    credit_days INTEGER NOT NULL DEFAULT 0,
    value_services TEXT NOT NULL DEFAULT '',
    original_developer_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    owner_id INTEGER NOT NULL REFERENCES users(id),
    team_id INTEGER REFERENCES teams(id) ON DELETE SET NULL,
    stage TEXT NOT NULL DEFAULT '待联系' CHECK (stage IN ('待联系','已联系','需求确认','已报价','暂缓开发','已流失','试单中','稳定合作','暂停合作','已终止')),
    last_follow_at TEXT,
    next_follow_at TEXT,
    remark TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    updated_at TEXT NOT NULL,
    deleted_at TEXT,
    deleted_by INTEGER REFERENCES users(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS quotes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    quote_no TEXT NOT NULL DEFAULT '',
    lane TEXT NOT NULL DEFAULT '',
    pol TEXT NOT NULL DEFAULT '',
    pod TEXT NOT NULL DEFAULT '',
    service_mode TEXT NOT NULL DEFAULT '',
    container_type TEXT NOT NULL DEFAULT '',
    carrier TEXT NOT NULL DEFAULT '',
    ocean_freight REAL NOT NULL DEFAULT 0,
    currency TEXT NOT NULL DEFAULT 'USD',
    surcharge TEXT NOT NULL DEFAULT '',
    transit_days INTEGER NOT NULL DEFAULT 0,
    valid_from TEXT,
    valid_until TEXT,
    status TEXT NOT NULL DEFAULT '待回复' CHECK (status IN ('待回复','已接受','已拒绝','已过期')),
    remark TEXT NOT NULL DEFAULT '',
    created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    deleted_at TEXT
);

CREATE TABLE IF NOT EXISTS shipments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    booking_no TEXT NOT NULL DEFAULT '',
    bl_no TEXT NOT NULL DEFAULT '',
    carrier TEXT NOT NULL DEFAULT '',
    vessel_voyage TEXT NOT NULL DEFAULT '',
    pol TEXT NOT NULL DEFAULT '',
    pod TEXT NOT NULL DEFAULT '',
    service_mode TEXT NOT NULL DEFAULT '',
    container_type TEXT NOT NULL DEFAULT '',
    container_qty INTEGER NOT NULL DEFAULT 1,
    etd TEXT,
    eta TEXT,
    status TEXT NOT NULL DEFAULT '已订舱' CHECK (status IN ('已订舱','已放舱','已开船','已到港','已签收','已取消')),
    gp_amount REAL NOT NULL DEFAULT 0,
    currency TEXT NOT NULL DEFAULT 'USD',
    remark TEXT NOT NULL DEFAULT '',
    created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    deleted_at TEXT
);

CREATE TABLE IF NOT EXISTS customer_transfers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    from_owner_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    to_owner_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    operator_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    reason TEXT NOT NULL DEFAULT '',
    transferred_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS followups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    user_id INTEGER NOT NULL REFERENCES users(id),
    -- 记录类型：未合作客户记「开发」过程，已合作客户记「合作」情况
    kind TEXT NOT NULL DEFAULT '开发' CHECK (kind IN ('开发','合作')),
    follow_time TEXT NOT NULL,
    method TEXT NOT NULL CHECK (method IN ('电话','微信','邮件','陌拜','拜访','展会','面谈','其他')),
    content TEXT NOT NULL,
    feedback TEXT NOT NULL DEFAULT '',
    result TEXT NOT NULL DEFAULT '',
    -- 客户卡点 / 异议：开发阶段是拒绝理由，合作阶段是异常与不满
    objection TEXT NOT NULL DEFAULT '',
    next_plan TEXT NOT NULL DEFAULT '',
    next_follow_at TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    customer_id INTEGER REFERENCES customers(id) ON DELETE SET NULL,
    owner_id INTEGER NOT NULL REFERENCES users(id),
    created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    due_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT '待处理' CHECK (status IN ('待处理','已完成','已取消')),
    completed_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    deleted_at TEXT
);

CREATE TABLE IF NOT EXISTS stage_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    from_stage TEXT,
    to_stage TEXT NOT NULL,
    operator_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    changed_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    action TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id INTEGER,
    detail TEXT NOT NULL DEFAULT '',
    ip TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    active INTEGER NOT NULL DEFAULT 1,
    sort_order INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS imports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    filename TEXT NOT NULL,
    total_rows INTEGER NOT NULL DEFAULT 0,
    success_rows INTEGER NOT NULL DEFAULT 0,
    failed_rows INTEGER NOT NULL DEFAULT 0,
    duplicate_rows INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'preview',
    detail TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS import_drafts (
    id TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    filename TEXT NOT NULL,
    payload TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_customers_owner ON customers(owner_id);
CREATE INDEX IF NOT EXISTS idx_customers_team ON customers(team_id);
CREATE INDEX IF NOT EXISTS idx_customers_created ON customers(created_at);
CREATE INDEX IF NOT EXISTS idx_customers_phone ON customers(phone);
CREATE INDEX IF NOT EXISTS idx_customers_company ON customers(company_name);
CREATE INDEX IF NOT EXISTS idx_customers_coop ON customers(cooperation_status, stage);
CREATE INDEX IF NOT EXISTS idx_quotes_customer ON quotes(customer_id, created_at);
CREATE INDEX IF NOT EXISTS idx_shipments_customer ON shipments(customer_id, etd);
CREATE INDEX IF NOT EXISTS idx_followups_customer ON followups(customer_id);
CREATE INDEX IF NOT EXISTS idx_followups_user_time ON followups(user_id, follow_time);
CREATE INDEX IF NOT EXISTS idx_tasks_owner ON tasks(owner_id, due_at);
CREATE INDEX IF NOT EXISTS idx_transfers_customer ON customer_transfers(customer_id);
CREATE INDEX IF NOT EXISTS idx_stage_customer ON stage_history(customer_id);
CREATE INDEX IF NOT EXISTS idx_audit_entity ON audit_logs(entity_type, entity_id);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);
"""


def connect() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH), timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 10000")
    return conn


def _users_table_needs_upgrade(conn: sqlite3.Connection) -> bool:
    row = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='users'").fetchone()
    if not row or not row["sql"]:
        return False
    sql = row["sql"]
    return ("'manager'" in sql) or ("'sales'" in sql) or ("permissions" not in sql)


def _upgrade_users_table_safely(conn: sqlite3.Connection) -> None:
    """Rebuild ``users`` for the two-account model.

    SQLite cannot alter a CHECK constraint in place, so the table is recreated
    while foreign keys are disabled.  Existing 销售主管 / 业务员 accounts are
    converted to 业务账户(staff); administrators stay administrators.  Only the
    ``users`` table itself is renamed, so ``users(id)`` references in other
    tables keep pointing at the recreated table.
    """
    conn.commit()
    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        conn.executescript(
            """
BEGIN IMMEDIATE;
DROP TABLE IF EXISTS users_migrated;
CREATE TABLE users_migrated (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    name TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('admin','staff')),
    team_id INTEGER REFERENCES teams(id) ON DELETE SET NULL,
    phone TEXT NOT NULL DEFAULT '',
    email TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','disabled')),
    permissions TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    last_login_at TEXT,
    deleted_at TEXT
);
INSERT INTO users_migrated
    (id, username, password_hash, name, role, team_id, phone, email, status, permissions, created_at, last_login_at, deleted_at)
SELECT id, username, password_hash, name,
       CASE WHEN role='admin' THEN 'admin' ELSE 'staff' END,
       team_id, phone, email, status, '{}', created_at, last_login_at, deleted_at
FROM users;
DROP TABLE users;
ALTER TABLE users_migrated RENAME TO users;
COMMIT;
"""
        )
    except Exception:
        try:
            conn.execute("ROLLBACK")
        except Exception:
            pass
        raise
    finally:
        conn.execute("PRAGMA foreign_keys = ON")
    violations = conn.execute("PRAGMA foreign_key_check").fetchall()
    if violations:
        raise RuntimeError(f"数据库迁移后外键校验失败：{violations[:3]}")


def _customers_table_needs_upgrade(conn: sqlite3.Connection) -> bool:
    row = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='customers'").fetchone()
    if not row or not row["sql"]:
        return False
    sql = row["sql"]
    return (
        ("'有意向'" in sql)
        or ("'已成交'" in sql)
        or ("'海外代理'" in sql)
        or ("'暂缓跟进'" in sql)
        or ("lane" in sql)
        or ("cooperation_status" not in sql)
        or ("profile_json" not in sql)
    )


COOP_STAGE_SQL = "('试单中','稳定合作','暂停合作','已终止')"


def _stage_case_expr(cols: set[str]) -> str:
    """把任意历史阶段的取值映射到当前阶段（未识别的原值保留）。"""
    from .config import STAGE_MIGRATION

    pairs = []
    for old, new in STAGE_MIGRATION.items():
        if old != new:
            pairs.append(f"WHEN '{old}' THEN '{new}'")
    if not pairs:
        return "stage"
    return "CASE stage " + " ".join(pairs) + " ELSE stage END"


def _upgrade_customers_table_safely(conn: sqlite3.Connection) -> None:
    """Rebuild ``customers`` for the two-type / coop-status model.

    SQLite 无法原地修改 CHECK 约束，也无法安全删列，因此整表重建：

    * 客户性质 6 类 → 2 类（海外代理/报关行/拖车行/仓储 并入「同行」）；
    * 阶段收敛为「未合作 6 阶段 + 已合作 4 阶段」，并派生出 ``cooperation_status``；
    * 新增 ``profile_json``（客户画像）与 ``coop_health``（合作健康度）；
    * 移除 ``lane/pol/pod/service_mode/container_types`` —— 取消主营航线与服务/箱型后
      不再维护这些字段，但**旧值会以「【旧档案】」附注保留到备注**，不静默丢弃历史信息。
    """
    conn.commit()
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(customers)")}
    legacy_cols = [c for c in ("lane", "pol", "pod", "service_mode", "container_types") if c in cols]
    stage_expr = _stage_case_expr(cols)

    def pick(name: str, fallback: str) -> str:
        return name if name in cols else fallback

    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        if legacy_cols:
            conn.execute("DROP TABLE IF EXISTS _cf_legacy")
            conn.execute(
                "CREATE TABLE _cf_legacy(id INTEGER PRIMARY KEY, lane TEXT, pol TEXT, pod TEXT, "
                "service_mode TEXT, container_types TEXT)"
            )
            sel = ", ".join(
                [
                    f"COALESCE({c},'')" if c in cols else "''"
                    for c in ("lane", "pol", "pod", "service_mode", "container_types")
                ]
            )
            conn.execute(f"INSERT INTO _cf_legacy SELECT id, {sel} FROM customers")

        type_expr = (
            "CASE customer_type "
            "WHEN '海外代理' THEN '同行' WHEN '报关行' THEN '同行' "
            "WHEN '拖车行' THEN '同行' WHEN '仓储' THEN '同行' "
            "ELSE customer_type END"
        )
        conn.executescript(
            f"""
BEGIN IMMEDIATE;
DROP TABLE IF EXISTS customers_migrated;
CREATE TABLE customers_migrated (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    company_name TEXT NOT NULL,
    customer_type TEXT NOT NULL CHECK (customer_type IN ('直客','同行')),
    contact_name TEXT NOT NULL DEFAULT '',
    position TEXT NOT NULL DEFAULT '',
    phone TEXT NOT NULL DEFAULT '',
    wechat TEXT NOT NULL DEFAULT '',
    email TEXT NOT NULL DEFAULT '',
    website TEXT NOT NULL DEFAULT '',
    city TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT '',
    level TEXT NOT NULL DEFAULT '普通' CHECK (level IN ('普通','重点')),
    cooperation_status TEXT NOT NULL DEFAULT '未合作' CHECK (cooperation_status IN ('未合作','已合作')),
    coop_health TEXT NOT NULL DEFAULT '',
    profile_json TEXT NOT NULL DEFAULT '{{}}',
    carriers TEXT NOT NULL DEFAULT '',
    monthly_volume REAL NOT NULL DEFAULT 0,
    volume_unit TEXT NOT NULL DEFAULT 'TEU',
    monthly_gp REAL NOT NULL DEFAULT 0,
    currency TEXT NOT NULL DEFAULT 'USD',
    incoterms TEXT NOT NULL DEFAULT '',
    payment_term TEXT NOT NULL DEFAULT '',
    credit_days INTEGER NOT NULL DEFAULT 0,
    value_services TEXT NOT NULL DEFAULT '',
    original_developer_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    owner_id INTEGER NOT NULL REFERENCES users(id),
    team_id INTEGER REFERENCES teams(id) ON DELETE SET NULL,
    stage TEXT NOT NULL DEFAULT '待联系' CHECK (stage IN ('待联系','已联系','需求确认','已报价','暂缓开发','已流失','试单中','稳定合作','暂停合作','已终止')),
    last_follow_at TEXT,
    next_follow_at TEXT,
    remark TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    updated_at TEXT NOT NULL,
    deleted_at TEXT,
    deleted_by INTEGER REFERENCES users(id) ON DELETE SET NULL
);
INSERT INTO customers_migrated
    (id, code, company_name, customer_type, contact_name, position, phone, wechat, email, website,
     city, source, level, cooperation_status, coop_health, profile_json, carriers,
     monthly_volume, volume_unit, monthly_gp, currency, incoterms, payment_term, credit_days,
     value_services, original_developer_id, owner_id, team_id, stage,
     last_follow_at, next_follow_at, remark, created_at, created_by, updated_at, deleted_at, deleted_by)
SELECT id, code, company_name, {type_expr}, {pick("contact_name", "''")}, {pick("position", "''")},
       {pick("phone", "''")}, {pick("wechat", "''")}, {pick("email", "''")}, {pick("website", "''")},
       {pick("city", "''")}, {pick("source", "''")}, {pick("level", "'普通'")},
       CASE WHEN ({stage_expr}) IN {COOP_STAGE_SQL} THEN '已合作' ELSE '未合作' END,
       CASE WHEN ({stage_expr}) IN {COOP_STAGE_SQL} THEN '正常' ELSE '' END,
       '{{}}',
       {pick("carriers", "''")},
       {pick("monthly_volume", "0")}, {pick("volume_unit", "'TEU'")}, {pick("monthly_gp", "0")},
       {pick("currency", "'USD'")}, {pick("incoterms", "''")}, {pick("payment_term", "''")},
       {pick("credit_days", "0")},
       {pick("value_services", "''")},
       {pick("original_developer_id", "NULL")}, owner_id, {pick("team_id", "NULL")},
       {stage_expr},
       last_follow_at, next_follow_at, {pick("remark", "''")}, created_at,
       {pick("created_by", "NULL")}, updated_at, deleted_at, {pick("deleted_by", "NULL")}
FROM customers;
DROP TABLE customers;
ALTER TABLE customers_migrated RENAME TO customers;
CREATE INDEX IF NOT EXISTS idx_customers_owner ON customers(owner_id);
CREATE INDEX IF NOT EXISTS idx_customers_team ON customers(team_id);
CREATE INDEX IF NOT EXISTS idx_customers_created ON customers(created_at);
CREATE INDEX IF NOT EXISTS idx_customers_phone ON customers(phone);
CREATE INDEX IF NOT EXISTS idx_customers_company ON customers(company_name);
CREATE INDEX IF NOT EXISTS idx_customers_coop ON customers(cooperation_status, stage);
COMMIT;
"""
        )

        # 旧阶段名同步翻译到阶段历史，详情页时间线才不会出现“已成交”这类旧词
        from .config import STAGE_MIGRATION

        for old, new in STAGE_MIGRATION.items():
            if old == new:
                continue
            conn.execute("UPDATE stage_history SET from_stage=? WHERE from_stage=?", (new, old))
            conn.execute("UPDATE stage_history SET to_stage=? WHERE to_stage=?", (new, old))

        # 曾经出过货的客户，即使阶段是「已流失」，也应当归为已合作（已终止）
        has_shipments = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='shipments'"
        ).fetchone()
        if has_shipments:
            conn.execute(
                "UPDATE customers SET cooperation_status='已合作', coop_health='正常' "
                "WHERE id IN (SELECT customer_id FROM shipments WHERE deleted_at IS NULL)"
            )
            conn.execute(
                "UPDATE customers SET stage='已终止' WHERE stage='已流失' AND cooperation_status='已合作'"
            )
            conn.execute(
                "UPDATE customers SET stage='试单中' WHERE stage='待联系' AND cooperation_status='已合作'"
            )

        # 旧主营航线 / 服务方式 / 箱型转成备注附注（字段取消，但历史信息不丢）
        if legacy_cols:
            for row in conn.execute("SELECT * FROM _cf_legacy ORDER BY id"):
                parts = []
                if row["lane"]:
                    parts.append("主营航线 " + row["lane"])
                if row["pol"] or row["pod"]:
                    parts.append(f"{row['pol'] or '?'}→{row['pod'] or '?'}")
                if row["service_mode"]:
                    parts.append(row["service_mode"])
                if row["container_types"]:
                    parts.append("箱型 " + row["container_types"].replace(",", "/"))
                if not parts:
                    continue
                note = "【旧档案】" + " · ".join(parts)
                conn.execute(
                    "UPDATE customers SET remark = TRIM(COALESCE(remark,'') || "
                    "CASE WHEN COALESCE(TRIM(remark),'') = '' THEN '' ELSE '；' END || ?) WHERE id=?",
                    (note, row["id"]),
                )
            conn.execute("DROP TABLE IF EXISTS _cf_legacy")
        conn.commit()
    except Exception:
        try:
            conn.execute("ROLLBACK")
        except Exception:
            pass
        raise
    finally:
        conn.execute("PRAGMA foreign_keys = ON")
    violations = conn.execute("PRAGMA foreign_key_check").fetchall()
    if violations:
        raise RuntimeError(f"客户表迁移后外键校验失败：{violations[:3]}")


def _followups_table_needs_upgrade(conn: sqlite3.Connection) -> bool:
    row = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='followups'").fetchone()
    if not row or not row["sql"]:
        return False
    sql = row["sql"]
    return ("kind" not in sql) or ("objection" not in sql) or ("'陌拜'" not in sql)


def _upgrade_followups_table_safely(conn: sqlite3.Connection) -> None:
    """跟进表增加「记录类型」与「卡点」，并放开陌拜/拜访/展会等方式。

    已有记录按当时的阶段推断类型：客户当时已合作 → 合作记录，否则开发记录。
    """
    conn.commit()
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(followups)")}
    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        conn.executescript(
            """
BEGIN IMMEDIATE;
DROP TABLE IF EXISTS followups_migrated;
CREATE TABLE followups_migrated (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    user_id INTEGER NOT NULL REFERENCES users(id),
    kind TEXT NOT NULL DEFAULT '开发' CHECK (kind IN ('开发','合作')),
    follow_time TEXT NOT NULL,
    method TEXT NOT NULL CHECK (method IN ('电话','微信','邮件','陌拜','拜访','展会','面谈','其他')),
    content TEXT NOT NULL,
    feedback TEXT NOT NULL DEFAULT '',
    result TEXT NOT NULL DEFAULT '',
    objection TEXT NOT NULL DEFAULT '',
    next_plan TEXT NOT NULL DEFAULT '',
    next_follow_at TEXT,
    created_at TEXT NOT NULL
);
INSERT INTO followups_migrated
    (id, customer_id, user_id, kind, follow_time, method, content, feedback, result, objection,
     next_plan, next_follow_at, created_at)
SELECT f.id, f.customer_id, f.user_id,
       CASE WHEN c.cooperation_status='已合作' THEN '合作' ELSE '开发' END,
       f.follow_time, f.method, f.content, f.feedback, f.result, '',
       f.next_plan, f.next_follow_at, f.created_at
FROM followups f LEFT JOIN customers c ON c.id=f.customer_id;
DROP TABLE followups;
ALTER TABLE followups_migrated RENAME TO followups;
CREATE INDEX IF NOT EXISTS idx_followups_customer ON followups(customer_id);
CREATE INDEX IF NOT EXISTS idx_followups_user_time ON followups(user_id, follow_time);
COMMIT;
"""
        )
        conn.commit()
    except Exception:
        try:
            conn.execute("ROLLBACK")
        except Exception:
            pass
        raise
    finally:
        conn.execute("PRAGMA foreign_keys = ON")
    violations = conn.execute("PRAGMA foreign_key_check").fetchall()
    if violations:
        raise RuntimeError(f"跟进表迁移后外键校验失败：{violations[:3]}")


def _profile_needs_upgrade(profile: dict) -> bool:
    """画像里是否还留着旧版字段（不在新字段表里、也不是自定义项）。"""
    if not isinstance(profile, dict):
        return False
    valid = {f["key"] for fields in PROFILE_FIELDS.values() for f in fields}
    valid.add(PROFILE_CUSTOM_KEY)
    return any(key not in valid for key in profile)


def _upgrade_profile(profile: dict) -> dict:
    """把旧画像字段搬到新结构：同名字段保留，其余转成「自定义描述」项，信息不丢。

    例：旧的 ``industry`` 转成 ``{"label": "所属行业", "value": "品牌方"}``；
    ``pain_point`` 直接落到新字段 ``feature``（主要特点），语义最接近。
    """
    if not isinstance(profile, dict) or not _profile_needs_upgrade(profile):
        return profile
    valid = {f["key"] for fields in PROFILE_FIELDS.values() for f in fields}
    out = {key: value for key, value in profile.items() if key in valid}
    custom = [item for item in (out.get(PROFILE_CUSTOM_KEY) or []) if isinstance(item, dict)]
    seen = {str(item.get("label") or "").strip() for item in custom}
    for key, value in profile.items():
        if key in valid or key == PROFILE_CUSTOM_KEY:
            continue
        content = "、".join(str(v) for v in value) if isinstance(value, list) else str(value or "")
        content = content.strip()
        if not content:
            continue
        # pain_point → feature：两者都是“这个客户的样子”，直接升级为主字段
        if key == "pain_point" and not out.get("feature"):
            out["feature"] = content
            continue
        label = PROFILE_LEGACY_LABELS.get(key, key)
        if label in seen:
            continue
        seen.add(label)
        custom.append({"label": label, "value": content})
    if custom:
        out[PROFILE_CUSTOM_KEY] = custom[:PROFILE_CUSTOM_LIMIT]
    return out


def _upgrade_profiles_if_needed(conn: sqlite3.Connection) -> None:
    """v3.0 → v3.1：画像字段换口径时，把存量数据迁移成新结构（幂等）。"""
    rows = conn.execute("SELECT id, profile_json FROM customers").fetchall()
    for row in rows:
        try:
            profile = json.loads(row["profile_json"] or "{}")
        except Exception:
            continue
        if not _profile_needs_upgrade(profile):
            continue
        upgraded = _upgrade_profile(profile)
        conn.execute(
            "UPDATE customers SET profile_json=? WHERE id=?",
            (json.dumps(upgraded, ensure_ascii=False, sort_keys=True), row["id"]),
        )
    conn.commit()


def _normalize_business_permissions(conn: sqlite3.Connection) -> None:
    """Merge stored permission flags with the current defaults."""
    import json

    from .config import DEFAULT_BUSINESS_PERMISSIONS

    rows = conn.execute("SELECT id, role, permissions FROM users").fetchall()
    for row in rows:
        try:
            stored = json.loads(row["permissions"] or "{}")
        except Exception:
            stored = {}
        if not isinstance(stored, dict):
            stored = {}
        if row["role"] == "admin":
            continue
        merged = {key: bool(stored.get(key, default)) for key, default in DEFAULT_BUSINESS_PERMISSIONS.items()}
        payload = json.dumps(merged, ensure_ascii=False, sort_keys=True)
        if payload != (row["permissions"] or ""):
            conn.execute("UPDATE users SET permissions=? WHERE id=?", (payload, row["id"]))
    conn.commit()


def init_database(reset: bool = False) -> None:
    if reset and DB_PATH.exists():
        # WAL sidecars must be removed together with the main database.
        for suffix in ("", "-wal", "-shm"):
            path = Path(str(DB_PATH) + suffix)
            if path.exists():
                path.unlink()
    conn = connect()
    try:
        if _users_table_needs_upgrade(conn):
            _upgrade_users_table_safely(conn)
        if _customers_table_needs_upgrade(conn):
            _upgrade_customers_table_safely(conn)
        conn.executescript(SCHEMA)
        # 跟进表的迁移依赖 customers.cooperation_status，必须在客户表之后
        if _followups_table_needs_upgrade(conn):
            _upgrade_followups_table_safely(conn)
        # 画像字段换口径：必须在种子之前，老客户的数据才能迁进新结构
        _upgrade_profiles_if_needed(conn)
        if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
            if SEED_DEMO:
                seed_demo(conn)
            else:
                seed_admin(conn)
        seed_sources_if_empty(conn)
        _normalize_business_permissions(conn)
        conn.commit()
    finally:
        conn.close()


def seed_admin(conn: sqlite3.Connection) -> None:
    """Create only the first administrator for a clean production install."""
    conn.execute(
        "INSERT INTO users(username,password_hash,name,role,team_id,permissions,status,created_at) VALUES (?,?,?,?,NULL,'{}','active',?)",
        (ADMIN_USERNAME, hash_password(ADMIN_PASSWORD), ADMIN_NAME, "admin", dt_str()),
    )
    conn.commit()


def seed_sources_if_empty(conn: sqlite3.Connection) -> None:
    """保证内置来源始终存在。

    旧库已有来源表时也要补齐新增项（例如本版新增的「电话开发」「线下陌拜」），
    因此这里是按名称 INSERT OR IGNORE，而不是“表空才插”。
    """
    ts = dt_str()
    for i, name in enumerate(DEFAULT_SOURCES):
        conn.execute(
            "INSERT OR IGNORE INTO sources(name, active, sort_order, created_at) VALUES (?,1,?,?)",
            (name, i, ts),
        )


def make_customer_code(conn: sqlite3.Connection, customer_id: int) -> str:
    return f"MX-{now().year}-{customer_id:04d}"


def insert_customer(conn: sqlite3.Connection, data: dict, *, code: str | None = None) -> int:
    """Insert a customer.  Code is derived from the auto-increment id when omitted."""

    values = {
        "code": code or f"TMP-{uuid.uuid4().hex}",
        "company_name": data["company_name"],
        "customer_type": data["customer_type"],
        "contact_name": data.get("contact_name", ""),
        "position": data.get("position", ""),
        "phone": data.get("phone", ""),
        "wechat": data.get("wechat", ""),
        "email": data.get("email", ""),
        "website": data.get("website", ""),
        "city": data.get("city", ""),
        "source": data.get("source", ""),
        "level": data.get("level", "普通"),
        "cooperation_status": data.get("cooperation_status", "未合作"),
        "coop_health": data.get("coop_health", ""),
        "profile_json": data.get("profile_json", "{}"),
        "carriers": data.get("carriers", ""),
        "monthly_volume": data.get("monthly_volume", 0) or 0,
        "volume_unit": data.get("volume_unit", "TEU"),
        "monthly_gp": data.get("monthly_gp", 0) or 0,
        "currency": data.get("currency", "USD"),
        "incoterms": data.get("incoterms", ""),
        "payment_term": data.get("payment_term", ""),
        "credit_days": data.get("credit_days", 0) or 0,
        "value_services": data.get("value_services", ""),
        "original_developer_id": data.get("original_developer_id"),
        "owner_id": data["owner_id"],
        "team_id": data.get("team_id"),
        "stage": data.get("stage", "待联系"),
        "last_follow_at": data.get("last_follow_at"),
        "next_follow_at": data.get("next_follow_at"),
        "remark": data.get("remark", ""),
        "created_at": data.get("created_at") or dt_str(),
        "created_by": data.get("created_by"),
        "updated_at": data.get("updated_at") or dt_str(),
        "deleted_at": data.get("deleted_at"),
        "deleted_by": data.get("deleted_by"),
    }
    cols = ", ".join(values.keys())
    marks = ", ".join(["?"] * len(values))
    cur = conn.execute(f"INSERT INTO customers({cols}) VALUES ({marks})", list(values.values()))
    cid = cur.lastrowid
    final_code = code or make_customer_code(conn, cid)
    conn.execute("UPDATE customers SET code=? WHERE id=?", (final_code, cid))
    return cid


def audit(conn: sqlite3.Connection, actor_id, action: str, entity_type: str, entity_id, detail, ip="", at=None):
    if not isinstance(detail, str):
        detail = json.dumps(detail, ensure_ascii=False)
    conn.execute(
        "INSERT INTO audit_logs(actor_id, action, entity_type, entity_id, detail, ip, created_at) VALUES (?,?,?,?,?,?,?)",
        (actor_id, action, entity_type, entity_id, detail, ip or "", at or dt_str()),
    )


def seed_demo(conn: sqlite3.Connection) -> None:
    """Create a realistic first-run dataset so every page can be evaluated.

    Accounts: 管理员用 CRM_ADMIN_PASSWORD（演示库默认见 DEMO_ADMIN_PASSWORD），
    业务账户统一用 DEMO_STAFF_PASSWORD。
    业务账户只能看到本人负责的客户；管理员可查看全部客户并管理业务账户。

    客户只有「直客 / 同行」两类，并按「未合作 / 已合作」两种状态分别沉淀
    开发过程记录与合作情况跟进；客户画像按性质分支（直客看货，同行看资源）。
    """
    ts = dt_str()
    team1 = conn.execute(
        "INSERT INTO teams(name, description, created_at) VALUES (?,?,?)",
        ("美西销售一组", "负责洛杉矶、长滩及美西口岸客户开发", ts),
    ).lastrowid
    team2 = conn.execute(
        "INSERT INTO teams(name, description, created_at) VALUES (?,?,?)",
        ("美东销售二组", "负责纽约、萨凡纳及美东口岸客户开发", ts),
    ).lastrowid

    users = [
        (ADMIN_USERNAME, ADMIN_NAME, "admin", None, ADMIN_PASSWORD, "13800000000", "admin@example.com", "active"),
        ("sales1", "李娜", "staff", team1, DEMO_STAFF_PASSWORD, "13800000003", "lina@example.com", "active"),
        ("sales2", "王强", "staff", team1, DEMO_STAFF_PASSWORD, "13800000004", "wangqiang@example.com", "active"),
        ("sales3", "陈静", "staff", team2, DEMO_STAFF_PASSWORD, "13800000005", "chenjing@example.com", "active"),
        ("sales4", "赵磊", "staff", team2, DEMO_STAFF_PASSWORD, "13800000006", "zhaolei@example.com", "active"),
        ("sales_old", "周敏", "staff", team1, DEMO_STAFF_PASSWORD, "13800000007", "zhoumin@example.com", "disabled"),
    ]
    user_ids = {}
    for username, name, role, team_id, pwd, phone, email, status in users:
        uid = conn.execute(
            "INSERT INTO users(username,password_hash,name,role,team_id,phone,email,permissions,status,created_at) VALUES (?,?,?,?,?,?,?,'{}',?,?)",
            (username, hash_password(pwd), name, role, team_id, phone, email, status, ts),
        ).lastrowid
        user_ids[username] = uid
    # 组长只是团队内的展示标识，不产生任何数据权限。
    conn.execute("UPDATE teams SET leader_id=? WHERE id=?", (user_ids["sales1"], team1))
    conn.execute("UPDATE teams SET leader_id=? WHERE id=?", (user_ids["sales3"], team2))
    team_by_user = {
        "admin": None, "sales1": team1, "sales2": team1,
        "sales3": team2, "sales4": team2, "sales_old": team1,
    }

    # 单票航线池：客户档案不再维护主营航线，但报价 / 出货单票仍需起运港与目的港。
    routes = [
        ("美西", "深圳盐田", "洛杉矶"), ("美西", "上海", "长滩"), ("美西", "宁波", "西雅图"),
        ("美东", "上海", "纽约"), ("美东", "厦门", "萨凡纳"), ("美东", "深圳蛇口", "迈阿密"),
        ("美中", "宁波", "芝加哥"), ("美中", "深圳盐田", "达拉斯"), ("加拿大", "青岛", "温哥华"),
        ("墨西哥", "上海", "墨西哥城"),
    ]

    # 客户主档：两类性质 + 两套画像（直客看货，同行看资源）
    companies = [
        {
            "company": "Pacific Bridge Logistics", "type": "同行", "stage": "稳定合作",
            "owner": "sales1", "days": 86, "route": 0, "health": "良好",
            "contact": "Michael Chen", "title": "Operations Manager", "phone": "+1 213-555-0188",
            "wechat": "mchen_la", "email": "michael@pacificbridge.com", "city": "Los Angeles",
            "source": "展会", "level": "重点",
            "carriers": "MATSON,COSCO", "vol": 45, "unit": "TEU", "gp": 6200,
            "incoterms": "FOB", "payment": "月结", "credit": 30, "services": "报关,拖车",
            "remark": "美西整柜主力同行，Matson 舱位稳定，旺季需提前锁柜。",
            "profile": {"main_routes": "美西整柜为主，兼做美中内陆点", "cargo_types": "普货、家具、户外用品",
                        "coop_model": "订舱代理", "monthly_volume": "45 TEU/月",
                        "decision_desc": "老板定价，操作主管对接日常",
                        "coop_forwarder": "MATSON 合约舱位，CMA 备选", "risk": "旺季舱位吃紧，需提前两周锁柜",
                        "custom": [{"label": "返点结算", "value": "月度对账，1% 返点"}]},
        },
        {
            "company": "Golden Gate Freight Inc.", "type": "同行", "stage": "已报价",
            "owner": "sales1", "days": 72, "route": 1,
            "contact": "Jennifer Wang", "title": "Sales Director", "phone": "+1 415-555-0132",
            "wechat": "jenny_gf", "email": "jennifer@goldengatefreight.com", "city": "San Francisco",
            "source": "老客户介绍", "level": "重点",
            "carriers": "CMA CGM,ONE", "vol": 32, "unit": "TEU", "gp": 4100,
            "incoterms": "EXW", "payment": "月结", "credit": 30, "services": "报关,仓储",
            "remark": "以拼箱与中小整柜为主，价格敏感，报价需附目的港费用明细。",
            "profile": {"main_routes": "旧金山本地拼箱与仓储分拨", "cargo_types": "普货、服装、小商品",
                        "coop_model": "订舱代理", "monthly_volume": "32 TEU/月",
                        "decision_desc": "老板娘一人拍板，比价非常细", "coop_forwarder": "自有拼箱渠道，整柜外放",
                        "risk": "压价频繁，报价周期长"},
        },
        {
            "company": "Summit Retail Group", "type": "直客", "stage": "需求确认",
            "owner": "sales1", "days": 64, "route": 2,
            "contact": "David Miller", "title": "Supply Chain Lead", "phone": "+1 206-555-0166",
            "wechat": "davidm_summit", "email": "david@summitretail.com", "city": "Seattle",
            "source": "官网询盘", "level": "重点",
            "carriers": "MATSON,ONE", "vol": 28, "unit": "TEU", "gp": 5200,
            "incoterms": "FOB", "payment": "月结", "credit": 45, "services": "报关,拖车,派送",
            "remark": "零售连锁自有品牌，旺季货量翻倍，需要预约派送。",
            "profile": {"platform": "独立站 + 亚马逊", "product": "家居零售自有品牌",
                        "export_countries": "美国、加拿大", "shipment_volume": "28 TEU/月",
                        "ship_freq": "每周", "decision_desc": "物流经理有决定权，旺季抢舱要提前谈",
                        "current_forwarder": "两家本地货代 + 一家海外仓", "feature": "旺季货量集中，派送预约经常超期",
                        "custom": [{"label": "旺季月份", "value": "9-11 月，货量翻倍"}]},
        },
        {
            "company": "AMZ Supply Chain LLC", "type": "同行", "stage": "已报价",
            "owner": "sales1", "days": 58, "route": 0,
            "contact": "Kevin Liu", "title": "General Manager", "phone": "+1 909-555-0144",
            "wechat": "kevin_amz", "email": "kevin@amzsupplychain.com", "city": "Ontario, CA",
            "source": "领英", "level": "重点",
            "carriers": "MATSON,ZIM", "vol": 60, "unit": "TEU", "gp": 7500,
            "incoterms": "FOB", "payment": "票结", "credit": 0, "services": "报关,拖车,仓储",
            "remark": "亚马逊卖家供应链服务商，出货频次高，要求 48 小时放舱。",
            "profile": {"main_routes": "亚马逊卖家专线，ONT8 / LAX9 为主", "cargo_types": "带电产品、家居、玩具",
                        "coop_model": "代操作", "monthly_volume": "60 TEU/月",
                        "decision_desc": "运营总监对接，要求 48 小时放舱",
                        "coop_forwarder": "舱位由我们代订，尾程用其海外仓", "risk": "要求账期，需控额度"},
        },
        {
            "company": "East Coast Cargo Solutions", "type": "同行", "stage": "已联系",
            "owner": "sales3", "days": 49, "route": 3,
            "contact": "Sophia Lee", "title": "VP Operations", "phone": "+1 201-555-0119",
            "wechat": "sophia_ec", "email": "sophia@eastcoastcargo.com", "city": "Newark",
            "source": "展会", "level": "普通",
            "carriers": "COSCO,EVERGREEN", "vol": 18, "unit": "TEU", "gp": 2600,
            "incoterms": "FOB", "payment": "月结", "credit": 30, "services": "报关,目的港清关",
            "remark": "美国东岸代理，可承接目的港清关与派送。",
            "profile": {"main_routes": "纽约目的港清关与派送", "cargo_types": "普货、食品、化工品",
                        "coop_model": "目的港代理", "monthly_volume": "18 TEU/月",
                        "decision_desc": "操作经理直接对接，响应快", "coop_forwarder": "只做目的港，起运舱位由我方提供",
                        "risk": "只做起运港以外环节，起运货量不稳定"},
        },
        {
            "company": "Evergreen Home Goods", "type": "直客", "stage": "已报价",
            "owner": "sales3", "days": 45, "route": 6,
            "contact": "Emily Davis", "title": "Import Manager", "phone": "+1 312-555-0177",
            "wechat": "emily_ehg", "email": "emily@evergreenhome.com", "city": "Chicago",
            "source": "阿里巴巴国际站", "level": "重点",
            "carriers": "COSCO,CMA CGM", "vol": 22, "unit": "TEU", "gp": 3300,
            "incoterms": "FOB", "payment": "月结", "credit": 30, "services": "报关,拖车,仓储",
            "remark": "家居品类，需内陆点拖车与仓储分拨。",
            "profile": {"platform": "亚马逊", "product": "家居布艺与收纳用品", "export_countries": "美国",
                        "shipment_volume": "22 TEU/月", "ship_freq": "每月",
                        "decision_desc": "采购主导，价格谈完再走流程", "current_forwarder": "现用一家宁波货代",
                        "feature": "芝加哥内陆拖车贵，仓储分拨要灵活"},
        },
        {
            "company": "Nova Electronics Trading", "type": "直客", "stage": "需求确认",
            "owner": "sales4", "days": 41, "route": 7,
            "contact": "Jason Zhou", "title": "Purchasing Manager", "phone": "+1 469-555-0108",
            "wechat": "jason_nova", "email": "jason@novaelectronics.com", "city": "Dallas",
            "source": "阿里巴巴国际站", "level": "普通",
            "carriers": "", "vol": 12000, "unit": "KG", "gp": 4000,
            "incoterms": "FOB", "payment": "票结", "credit": 0, "services": "报关,派送",
            "remark": "电子产品空运，时效敏感，注意带电货申报。",
            "profile": {"platform": "亚马逊 + 独立站", "product": "消费电子与配件",
                        "export_countries": "美国、墨西哥", "shipment_volume": "12000 KG/月，空运为主",
                        "ship_freq": "每两周", "decision_desc": "老板直接拍板，要求当天回复",
                        "feature": "带电货申报复杂，空运时效不稳"},
        },
        {
            "company": "Blue Horizon Forwarding", "type": "同行", "stage": "稳定合作",
            "owner": "sales4", "days": 38, "route": 5, "health": "良好",
            "contact": "Olivia Brown", "title": "Air & Ocean Manager", "phone": "+1 305-555-0126",
            "wechat": "olivia_bh", "email": "olivia@bluehorizonfwd.com", "city": "Miami",
            "source": "老客户介绍", "level": "重点",
            "carriers": "MSC,ONE", "vol": 25, "unit": "TEU", "gp": 3600,
            "incoterms": "FOB", "payment": "月结", "credit": 30, "services": "报关,目的港清关",
            "remark": "迈阿密代理，合作两年，需保持舱位优先级。",
            "profile": {"main_routes": "迈阿密目的港，美东小港口", "cargo_types": "普货、建材",
                        "coop_model": "订舱代理", "monthly_volume": "25 TEU/月",
                        "decision_desc": "老板拍价，操作两人跟单", "coop_forwarder": "与我们长期合作，ONE 备选",
                        "risk": "对舱位优先级要求高"},
        },
        {
            "company": "Crescent Moon Apparel", "type": "直客", "stage": "已联系",
            "owner": "sales1", "days": 35, "route": 0,
            "contact": "Grace Kim", "title": "Sourcing Director", "phone": "+1 213-555-0193",
            "wechat": "grace_cm", "email": "grace@crescentmoon.com", "city": "Los Angeles",
            "source": "展会", "level": "普通",
            "carriers": "", "vol": 65, "unit": "CBM", "gp": 2800,
            "incoterms": "EXW", "payment": "票结", "credit": 0, "services": "报关,仓储",
            "remark": "服装拼箱，SKU 多，需要贴标换标服务。",
            "profile": {"platform": "SHEIN + 独立站", "product": "快时尚服装",
                        "export_countries": "美国", "shipment_volume": "65 CBM/月",
                        "ship_freq": "每月", "decision_desc": "外贸经理对接，SKU 由买手定",
                        "feature": "SKU 多，需要贴标换标与拼箱集货"},
        },
        {
            "company": "Pioneer Auto Parts", "type": "直客", "stage": "试单中",
            "owner": "sales2", "days": 33, "route": 6, "health": "正常",
            "contact": "Robert Hall", "title": "Logistics Manager", "phone": "+1 216-555-0121",
            "wechat": "robert_pap", "email": "robert@pioneerautoparts.com", "city": "Cleveland",
            "source": "电话开发", "level": "重点",
            "carriers": "COSCO,HAPAG-LLOYD", "vol": 16, "unit": "TEU", "gp": 2400,
            "incoterms": "FOB", "payment": "月结", "credit": 30, "services": "报关,拖车",
            "remark": "汽配客户，首批试单在途，重点确认清关与拆柜配合。",
            "profile": {"platform": "亚马逊 + eBay", "product": "汽车配件",
                        "export_countries": "美国、加拿大", "shipment_volume": "16 TEU/月",
                        "ship_freq": "每月", "decision_desc": "物流经理推动，老板看毛利",
                        "current_forwarder": "现用一家上海货代", "feature": "目的港仓储费用高，拆柜慢"},
        },
        {
            "company": "Skyline E-commerce", "type": "直客", "stage": "试单中",
            "owner": "sales3", "days": 31, "route": 1, "health": "正常",
            "contact": "Amy Zhang", "title": "Founder", "phone": "+1 626-555-0174",
            "wechat": "amy_skyline", "email": "amy@skylineecom.com", "city": "Pasadena",
            "source": "电话开发", "level": "普通",
            "carriers": "ZIM", "vol": 9, "unit": "TEU", "gp": 1800,
            "incoterms": "DDP", "payment": "票结", "credit": 0, "services": "报关,派送,贴标换标",
            "remark": "DDP 一站式需求，试单阶段，关注头程时效。",
            "profile": {"platform": "TEMU + TikTok Shop", "product": "小家电",
                        "export_countries": "美国", "shipment_volume": "9 TEU/月",
                        "ship_freq": "每周", "decision_desc": "老板一人决策，要 DDP 一站式",
                        "feature": "头程时效要求高，旺季爆单"},
        },
        {
            "company": "United Trans Logistics", "type": "同行", "stage": "暂缓开发",
            "owner": "sales2", "days": 30, "route": 0,
            "contact": "Tommy Wu", "title": "Operations Director", "phone": "+1 562-555-0149",
            "wechat": "tommy_utl", "email": "tommy@unitedtranslog.com", "city": "Long Beach",
            "source": "线下陌拜", "level": "普通",
            "carriers": "", "vol": 6, "unit": "TEU", "gp": 700,
            "incoterms": "FOB", "payment": "票结", "credit": 0, "services": "拖车",
            "remark": "拖车行，去年两次临时涨价，先暂停开发，半年后再评估。",
            "profile": {"main_routes": "美西港口拖车与短驳", "cargo_types": "重货、机械配件",
                        "coop_model": "代操作", "monthly_volume": "6 TEU/月",
                        "decision_desc": "调度主管对接，临时需求多", "coop_forwarder": "自有拖车，舱位从市场采购",
                        "risk": "报价不稳，去年两次临时涨价"},
        },
        {
            "company": "Maple Leaf Trading Co.", "type": "直客", "stage": "已联系",
            "owner": "sales4", "days": 28, "route": 8,
            "contact": "Daniel Roy", "title": "Import Manager", "phone": "+1 416-555-0182",
            "wechat": "daniel_ml", "email": "daniel@mapleleaftrading.ca", "city": "Toronto",
            "source": "线下陌拜", "level": "普通",
            "carriers": "", "vol": 8, "unit": "TEU", "gp": 900,
            "incoterms": "FOB", "payment": "票结", "credit": 0, "services": "报关",
            "remark": "加拿大线客户，首次接触，需确认清关与派送能力。",
            "profile": {"platform": "阿里巴巴国际站", "product": "建材与五金", "export_countries": "加拿大",
                        "shipment_volume": "8 TEU/月", "ship_freq": "每季度",
                        "decision_desc": "老板拍板，决策链最短", "feature": "加拿大线选择少，清关慢"},
        },
        {
            "company": "Pacific Coast Furniture", "type": "直客", "stage": "已报价",
            "owner": "sales1", "days": 26, "route": 0,
            "contact": "Linda Park", "title": "Logistics Manager", "phone": "+1 714-555-0198",
            "wechat": "linda_pcf", "email": "linda@pacificcoastfurniture.com", "city": "Anaheim",
            "source": "展会", "level": "重点",
            "carriers": "MATSON", "vol": 20, "unit": "TEU", "gp": 3200,
            "incoterms": "FOB", "payment": "月结", "credit": 30, "services": "报关,拖车,仓储",
            "remark": "户外与客厅家具，超重柜多，报价需注明超重附加费。",
            "profile": {"platform": "独立站 + 线下门店", "product": "户外与客厅家具",
                        "export_countries": "美国", "shipment_volume": "20 TEU/月，超重柜多",
                        "ship_freq": "每月", "decision_desc": "物流经理执行，采购总监控成本",
                        "feature": "超重柜与旺季舱位紧张"},
        },
        {
            "company": "Global Reach Express", "type": "同行", "stage": "稳定合作",
            "owner": "sales3", "days": 24, "route": 7, "health": "良好",
            "contact": "Peter Xu", "title": "General Manager", "phone": "+1 469-555-0161",
            "wechat": "peter_gre", "email": "peter@globalreachexpress.com", "city": "Dallas",
            "source": "老客户介绍", "level": "重点",
            "carriers": "COSCO", "vol": 22, "unit": "TEU", "gp": 3000,
            "incoterms": "FOB", "payment": "月结", "credit": 45, "services": "报关,拖车,仓储",
            "remark": "美中内陆点直拼，整柜为主，拼箱需外协。",
            "profile": {"main_routes": "美中内陆点直拼，芝加哥 / 达拉斯", "cargo_types": "普货、汽配、家居",
                        "coop_model": "订舱代理", "monthly_volume": "22 TEU/月",
                        "decision_desc": "老板与操作总监双线沟通，决策偏慢",
                        "coop_forwarder": "COSCO 合约，内陆点自有报关", "risk": "只做整柜，拼箱需外协"},
        },
        {
            "company": "Sunrise Pet Supplies", "type": "直客", "stage": "已联系",
            "owner": "sales2", "days": 22, "route": 1,
            "contact": "Nancy Wu", "title": "Purchasing", "phone": "+1 909-555-0113",
            "wechat": "nancy_sps", "email": "nancy@sunrisepet.com", "city": "Rancho Cucamonga",
            "source": "电话开发", "level": "普通",
            "carriers": "", "vol": 5, "unit": "TEU", "gp": 800,
            "incoterms": "FOB", "payment": "票结", "credit": 0, "services": "报关,贴标换标",
            "remark": "宠物用品，退货换标需求多，可切增值服务。",
            "profile": {"platform": "亚马逊", "product": "宠物用品", "export_countries": "美国、加拿大",
                        "shipment_volume": "5 TEU/月", "ship_freq": "每两周",
                        "decision_desc": "采购对接，退货处理要人盯", "feature": "退货换标需求多，处理不及时"},
        },
        {
            "company": "Atlantic Home Living", "type": "直客", "stage": "稳定合作",
            "owner": "sales4", "days": 20, "route": 3, "health": "预警",
            "contact": "Mark Adams", "title": "Logistics Manager", "phone": "+1 973-555-0155",
            "wechat": "mark_ahl", "email": "mark@atlantichome.com", "city": "Newark",
            "source": "官网询盘", "level": "重点",
            "carriers": "COSCO,EVERGREEN", "vol": 14, "unit": "TEU", "gp": 2100,
            "incoterms": "FOB", "payment": "月结", "credit": 30, "services": "报关,派送",
            "remark": "美东家居软装，近两月货量下滑，需排查是否被同行分走。",
            "profile": {"platform": "亚马逊 + 沃尔玛", "product": "家居软装", "export_countries": "美国",
                        "shipment_volume": "14 TEU/月", "ship_freq": "每月",
                        "decision_desc": "物流经理拍板，注重服务响应", "feature": "美东港口拥堵，派送延误敏感"},
        },
        {
            "company": "West Coast Auto Group", "type": "直客", "stage": "已联系",
            "owner": "sales2", "days": 18, "route": 0,
            "contact": "Tony Rivera", "title": "Owner", "phone": "+1 310-555-0136",
            "wechat": "tony_wca", "email": "tony@westcoastauto.com", "city": "Gardena",
            "source": "线下陌拜", "level": "普通",
            "carriers": "", "vol": 7, "unit": "TEU", "gp": 1000,
            "incoterms": "EXW", "payment": "票结", "credit": 0, "services": "报关,仓储",
            "remark": "汽配与改装件，客户在港口附近，可上门拜访。",
            "profile": {"platform": "eBay + 独立站", "product": "汽配与改装件",
                        "export_countries": "美国、墨西哥", "shipment_volume": "7 TEU/月",
                        "ship_freq": "每月", "decision_desc": "老板一人谈，价格与时效都要",
                        "feature": "目的港拆柜与自提协调麻烦"},
        },
        {
            "company": "Starline Logistics", "type": "同行", "stage": "稳定合作",
            "owner": "sales1", "days": 16, "route": 1, "health": "良好",
            "contact": "Eric Ma", "title": "Director", "phone": "+1 562-555-0102",
            "wechat": "eric_starline", "email": "eric@starlinelogistics.com", "city": "Long Beach",
            "source": "电话开发", "level": "普通",
            "carriers": "MATSON,ONE", "vol": 19, "unit": "TEU", "gp": 2700,
            "incoterms": "FOB", "payment": "票结", "credit": 0, "services": "报关,拖车",
            "remark": "长滩本地操作团队，规模不大但配合度高。",
            "profile": {"main_routes": "长滩本地操作与拆柜", "cargo_types": "普货、家具",
                        "coop_model": "订舱代理", "monthly_volume": "19 TEU/月",
                        "decision_desc": "负责人即老板，微信一句就定", "coop_forwarder": "市场采购舱位，与我们互补",
                        "risk": "规模小，旺季吃不下大票"},
        },
        {
            "company": "Redwood Outdoor Gear", "type": "直客", "stage": "需求确认",
            "owner": "sales3", "days": 14, "route": 6,
            "contact": "Kate Morgan", "title": "Logistics Manager", "phone": "+1 303-555-0124",
            "wechat": "kate_rog", "email": "kate@redwoodoutdoor.com", "city": "Denver",
            "source": "展会", "level": "普通",
            "carriers": "COSCO", "vol": 11, "unit": "TEU", "gp": 1600,
            "incoterms": "FOB", "payment": "月结", "credit": 30, "services": "报关,派送",
            "remark": "户外装备，季节性明显，需在旺季前锁定舱位。",
            "profile": {"platform": "独立站", "product": "户外装备", "export_countries": "美国、加拿大",
                        "shipment_volume": "11 TEU/月（旺季）", "ship_freq": "每季度",
                        "decision_desc": "物流经理对接，季节性备货由其发起", "feature": "季节性明显，淡季几乎不出货"},
        },
        {
            "company": "Harbor Point Trading", "type": "同行", "stage": "已终止",
            "owner": "sales3", "days": 13, "route": 2, "health": "流失风险",
            "contact": "Alan Tsai", "title": "Warehouse Manager", "phone": "+1 253-555-0169",
            "wechat": "alan_hpt", "email": "alan@harborpoint.com", "city": "Tacoma",
            "source": "线下陌拜", "level": "普通",
            "carriers": "", "vol": 3, "unit": "TEU", "gp": 300,
            "incoterms": "FOB", "payment": "票结", "credit": 0, "services": "仓储",
            "remark": "海外仓一件代发，系统对接差、库存不准，本年已终止合作。",
            "profile": {"main_routes": "洛杉矶海外仓与一件代发", "cargo_types": "电商小包、家居",
                        "coop_model": "代操作", "monthly_volume": "3 TEU/月",
                        "decision_desc": "老板亲自对接，对系统要求高", "coop_forwarder": "头程找我们，尾程自有海外仓",
                        "risk": "系统对接差，库存数据不准，已终止"},
        },
        {
            "company": "Bright Future Imports", "type": "直客", "stage": "已报价",
            "owner": "sales1", "days": 11, "route": 1,
            "contact": "Ivy Chen", "title": "Foreign Trade Manager", "phone": "+1 626-555-0147",
            "wechat": "ivy_bfi", "email": "ivy@brightfutureimports.com", "city": "El Monte",
            "source": "阿里巴巴国际站", "level": "普通",
            "carriers": "", "vol": 4, "unit": "TEU", "gp": 500,
            "incoterms": "EXW", "payment": "票结", "credit": 0, "services": "报关",
            "remark": "小商品客户，单票货值低，对价格极度敏感。",
            "profile": {"platform": "阿里巴巴国际站 + 展会", "product": "日用小商品",
                        "export_countries": "美国", "shipment_volume": "4 TEU/月",
                        "ship_freq": "不定期", "decision_desc": "外贸经理对接，老板只看价格",
                        "feature": "单票货值低，只比价格"},
        },
        {
            "company": "Continental Freight Network", "type": "同行", "stage": "暂停合作",
            "owner": "sales2", "days": 10, "route": 9, "health": "预警",
            "contact": "Carlos Mendez", "title": "Branch Manager", "phone": "+1 915-555-0178",
            "wechat": "carlos_cfn", "email": "carlos@continentalfreight.com", "city": "El Paso",
            "source": "老客户介绍", "level": "普通",
            "carriers": "", "vol": 6, "unit": "TEU", "gp": 800,
            "incoterms": "FOB", "payment": "月结", "credit": 30, "services": "报关,目的港清关",
            "remark": "墨西哥清关代理，政策变动期走货暂停，待恢复后重启。",
            "profile": {"main_routes": "墨西哥清关与美墨陆运", "cargo_types": "汽配、建材、普货",
                        "coop_model": "目的港代理", "monthly_volume": "6 TEU/月",
                        "decision_desc": "墨西哥当地负责人对接，时差沟通慢", "coop_forwarder": "清关自有，头程由我们安排",
                        "risk": "墨西哥政策变动频繁，走货不稳定"},
        },
        {
            "company": "Urban Style Wholesale", "type": "直客", "stage": "稳定合作",
            "owner": "sales_old", "days": 9, "route": 0, "health": "正常",
            "contact": "Helen Zhou", "title": "Buyer", "phone": "+1 213-555-0111",
            "wechat": "helen_usw", "email": "helen@urbanstylewholesale.com", "city": "Los Angeles",
            "source": "电话开发", "level": "普通",
            "carriers": "MATSON", "vol": 12, "unit": "TEU", "gp": 1700,
            "incoterms": "FOB", "payment": "票结", "credit": 0, "services": "报关,拖车",
            "remark": "服饰批发，交期紧，需要周班舱位（原负责人已离职，待回收）。",
            "profile": {"platform": "独立站 + 批发", "product": "快时尚服饰批发", "export_countries": "美国",
                        "shipment_volume": "12 TEU/月", "ship_freq": "每月",
                        "decision_desc": "采购与买手双线，交期逼得紧", "feature": "交期紧，需要周班舱位"},
        },
        {
            "company": "Northern Lights Seafood", "type": "直客", "stage": "试单中",
            "owner": "sales_old", "days": 8, "route": 3, "health": "正常",
            "contact": "Grace Lin", "title": "Owner", "phone": "+1 617-555-0153",
            "wechat": "grace_nls", "email": "grace@northernlightsseafood.com", "city": "Boston",
            "source": "展会", "level": "重点",
            "carriers": "ONE", "vol": 5, "unit": "TEU", "gp": 2200,
            "incoterms": "CIF", "payment": "月结", "credit": 30, "services": "报关,拖车",
            "remark": "冷冻海鲜，冷柜插电与温控要求高，首批试单在途。",
            "profile": {"platform": "线下批发 + 独立站", "product": "冷冻海鲜",
                        "export_countries": "美国、加拿大", "shipment_volume": "5 TEU/月，冷柜为主",
                        "ship_freq": "每月", "decision_desc": "老板亲自盯温控与到港时间",
                        "feature": "冷柜插电与温控要求高",
                        "custom": [{"label": "冷柜要求", "value": "全程 -18℃，插电柜优先"}]},
        },
        {
            "company": "Metro Supply Partners", "type": "同行", "stage": "待联系",
            "owner": "sales1", "days": 1, "route": 2,
            "contact": "Fiona Yang", "title": "Operations Lead", "phone": "+1 718-555-0187",
            "wechat": "fiona_msp", "email": "fiona@metrosupply.com", "city": "Brooklyn",
            "source": "线下陌拜", "level": "普通",
            "carriers": "", "vol": 0, "unit": "TEU", "gp": 0,
            "incoterms": "", "payment": "", "credit": 0, "services": "",
            "remark": "展会拿到名片，尚未首次触达。",
            "profile": {},
        },
        {
            "company": "Coastal Kitchenware", "type": "直客", "stage": "待联系",
            "owner": "sales3", "days": 3, "route": 1,
            "contact": "Brian Hall", "title": "Founder", "phone": "+1 949-555-0129",
            "wechat": "brian_ck", "email": "brian@coastalkitchenware.com", "city": "Irvine",
            "source": "官网询盘", "level": "普通",
            "carriers": "", "vol": 0, "unit": "TEU", "gp": 0,
            "incoterms": "", "payment": "", "credit": 0, "services": "",
            "remark": "官网询盘留下表单，待首次电话触达。",
            "profile": {"platform": "亚马逊", "product": "厨具"},
        },
        {
            "company": "Alpha Sports Nutrition", "type": "直客", "stage": "稳定合作",
            "owner": "sales4", "days": 120, "route": 0, "health": "良好",
            "contact": "Tina Nguyen", "title": "Supply Chain Lead", "phone": "+1 702-555-0175",
            "wechat": "tina_asn", "email": "tina@alphasports.com", "city": "Las Vegas",
            "source": "领英", "level": "重点",
            "carriers": "MATSON,ZIM", "vol": 35, "unit": "TEU", "gp": 5400,
            "incoterms": "FOB", "payment": "月结", "credit": 30, "services": "报关,拖车,仓储,派送",
            "remark": "保健品客户，全年稳定出货，旺季需提前锁舱。",
            "profile": {"platform": "亚马逊 + 独立站", "product": "运动营养品", "export_countries": "美国",
                        "shipment_volume": "35 TEU/月", "ship_freq": "每周",
                        "decision_desc": "供应链负责人对接，老板看毛利", "feature": "旺季舱位与海外仓库存周转"},
        },
        {
            "company": "Pacific Rim Consolidators", "type": "同行", "stage": "暂停合作",
            "owner": "sales2", "days": 27, "route": 2, "health": "预警",
            "contact": "Sam Lee", "title": "Director", "phone": "+1 253-555-0138",
            "wechat": "sam_prc", "email": "sam@pacificrimconsol.com", "city": "Tacoma",
            "source": "老客户介绍", "level": "普通",
            "carriers": "", "vol": 55, "unit": "CBM", "gp": 2400,
            "incoterms": "FOB", "payment": "月结", "credit": 30, "services": "报关,仓储",
            "remark": "拼箱集运商，塔科马拆箱分拨；因货损投诉暂缓走货。",
            "profile": {"main_routes": "塔科马拆箱分拨，拼箱集货", "cargo_types": "拼箱普货、电商货",
                        "coop_model": "拼箱集货", "monthly_volume": "55 CBM/月",
                        "decision_desc": "老板直接谈，价格极敏感", "coop_forwarder": "自有合约舱位，塔科马海外仓",
                        "risk": "拼箱货损投诉多，暂缓走货",
                        "custom": [{"label": "投诉记录", "value": "近半年 2 起货损，均已赔付结案"}]},
        },
        {
            "company": "Lakeside Furniture Direct", "type": "直客", "stage": "待联系",
            "owner": "sales2", "days": 0, "route": 6,
            "contact": "Karen White", "title": "Buyer", "phone": "+1 216-555-0143",
            "wechat": "karen_lfd", "email": "karen@lakesidefurniture.com", "city": "Cleveland",
            "source": "线下陌拜", "level": "普通",
            "carriers": "", "vol": 0, "unit": "TEU", "gp": 0,
            "incoterms": "", "payment": "", "credit": 0, "services": "",
            "remark": "今天刚建档，待确认芝加哥仓储方案。",
            "profile": {},
        },
    ]

    # ---------------------------------------------------------------- 开发 / 合作记录话术池
    dev_openings = [
        "首次电话触达{contact}，确认对方是{company}的物流对接人，介绍我们在美线的整柜与拼箱资源。",
        "按名片上的地址直接上门陌拜{company}，前台转接{contact}，简短介绍公司背景并留下联系方式。",
        "展会现场与{contact}交换名片，对方提到今年美线出货量有增长，愿意接收报价。",
        "通过领英找到{contact}，发送公司介绍与美线案例，对方回复愿意进一步沟通。",
        "老客户介绍认识{contact}，对方目前有固定合作货代，但愿意保留一个备用供应商。",
    ]
    dev_follows = [
        "电话回访{contact}，客户正在评估两家货代的时效，重点问了洛杉矶清关与拖车配合。",
        "微信发送美线整柜报价与船期表给{contact}，客户表示会内部比价后回复。",
        "邮件发送公司资质与操作流程给{contact}，客户确认已收到，等待其上级审批。",
        "再次上门拜访{company}，与{contact}当面沟通旺季舱位保障与账期方案。",
        "电话跟进{contact}，客户反馈上批货出现延误，正在重新评估供应商。",
    ]
    dev_feedbacks = [
        "客户目前有固定合作货代，但愿意保持联系并接收报价。",
        "客户询问中国到美西的海派时效及清关配合要求。",
        "客户对价格较敏感，希望先看一票试单报价。",
        "客户反馈近期货量稳定，正在评估新增备用供应商。",
        "客户已收到方案，内部还在走审批流程。",
    ]
    dev_objections = [
        "嫌报价比现用货代高 40-60 美元/柜。",
        "担心旺季舱位拿不到，要求书面保障。",
        "账期只能接受月结 30 天，超过就不谈。",
        "对目的港派送时效有顾虑，曾被其他货代延误。",
        "",
    ]
    dev_plans = [
        "一周后再次电话回访，确认比价结果。",
        "整理同航线案例与准班率数据发给客户。",
        "预约视频会议介绍操作流程与客服响应机制。",
        "根据客户实际货量准备阶梯报价。",
        "持续关注客户出货节奏，等下一票再切入。",
    ]
    coop_openings = [
        "微信回访{contact}，确认本批出货计划与舱位需求，客户反馈一切正常。",
        "电话跟进{contact}，核对上批货到港与签收情况，客户确认已顺利签收。",
        "上门拜访{company}，与{contact}回顾上月出货数据并沟通下季度计划。",
        "邮件发送本月出货与毛利汇总给{contact}，客户回复认可。",
        "电话回访{contact}，客户提到近期有一票急货需要加急处理。",
    ]
    coop_feedbacks = [
        "客户反馈舱位与时效都稳定，愿意继续加大货量。",
        "客户提到目的港派送偶有延误，希望加强预约管理。",
        "客户表示本月出货量比上月略降，原因是自身订单减少。",
        "客户对账期与对账流程没有异议，财务配合顺畅。",
        "客户反馈同行报价更低，需要我们在价格上给支持。",
    ]
    coop_objections = [
        "目的港派送预约被取消过一次。",
        "本月对账单出现一笔费用争议，已协商解决。",
        "客户要求延长账期至 45 天。",
        "",
    ]
    coop_plans = [
        "下周提供下月舱位预排，锁定旺季舱位。",
        "协调目的港代理优化派送预约流程。",
        "整理季度复盘报告，约客户面谈。",
        "与财务确认账期方案后回复客户。",
        "持续跟进本月出货与毛利变化。",
    ]

    # 方式与话术一一对应：coop_openings 第 1 条是微信回访，方法就必须是微信
    coop_methods = ["微信", "电话", "拜访", "邮件", "电话"]
    dev_open_methods = ["电话", "陌拜", "展会", "微信", "面谈"]
    dev_follow_methods = ["电话", "微信", "邮件", "拜访", "电话"]

    coop_stages = ("试单中", "稳定合作", "暂停合作", "已终止")
    stage_paths = {
        "待联系": ["待联系"],
        "已联系": ["待联系", "已联系"],
        "需求确认": ["待联系", "已联系", "需求确认"],
        "已报价": ["待联系", "已联系", "需求确认", "已报价"],
        "暂缓开发": ["待联系", "已联系", "需求确认", "暂缓开发"],
        "已流失": ["待联系", "已联系", "已流失"],
        "试单中": ["待联系", "已联系", "需求确认", "已报价", "试单中"],
        "稳定合作": ["待联系", "已联系", "需求确认", "已报价", "试单中", "稳定合作"],
        "暂停合作": ["待联系", "已联系", "需求确认", "已报价", "试单中", "稳定合作", "暂停合作"],
        "已终止": ["待联系", "已联系", "需求确认", "已报价", "试单中", "稳定合作", "已终止"],
    }
    # 每个阶段大致对应几条过程记录（未合作＝开发记录，已合作＝合作记录）
    records_by_stage = {
        "待联系": 1, "已联系": 2, "需求确认": 3, "已报价": 4, "暂缓开发": 3, "已流失": 2,
        "试单中": 3, "稳定合作": 5, "暂停合作": 4, "已终止": 3,
    }

    customer_ids = {}
    for idx, item in enumerate(companies):
        company = item["company"]
        contact = item["contact"]
        owner = item["owner"]
        stage = item["stage"]
        created_days = item["days"]
        owner_id = user_ids[owner]
        team_id = team_by_user[owner]
        created_at = days_ago(created_days, 9, 20 + idx % 30) if created_days else days_ago(0, 9, 15)
        coop_status = "已合作" if stage in coop_stages else "未合作"
        data = {
            "company_name": company,
            "customer_type": item["type"],
            "contact_name": contact,
            "position": item["title"],
            "phone": item["phone"],
            "wechat": item["wechat"],
            "email": item["email"],
            "website": "https://www." + item["email"].split("@")[1] if item["email"] else "",
            "city": item["city"],
            "source": item["source"],
            "level": item["level"],
            "cooperation_status": coop_status,
            "coop_health": item.get("health", "正常" if coop_status == "已合作" else ""),
            "profile_json": json.dumps(item["profile"], ensure_ascii=False),
            "carriers": item["carriers"],
            "monthly_volume": item["vol"],
            "volume_unit": item["unit"],
            "monthly_gp": item["gp"],
            "currency": "USD",
            "incoterms": item["incoterms"],
            "payment_term": item["payment"],
            "credit_days": item["credit"],
            "value_services": item["services"],
            "original_developer_id": owner_id,
            "owner_id": owner_id,
            "team_id": team_id,
            "stage": stage,
            "last_follow_at": None,
            "next_follow_at": None,
            "remark": item["remark"],
            "created_at": dt_str(created_at),
            "created_by": owner_id,
            "updated_at": dt_str(created_at),
        }
        cid = insert_customer(conn, data)
        customer_ids[company] = cid

        # ---- 阶段历史：从待联系一路推进到当前阶段，详情页时间线才完整
        path = stage_paths[stage]
        cursor = created_at
        prev = None
        for step in path:
            conn.execute(
                "INSERT INTO stage_history(customer_id,from_stage,to_stage,operator_id,changed_at) VALUES (?,?,?,?,?)",
                (cid, prev, step, owner_id, dt_str(cursor)),
            )
            prev = step
            cursor = cursor + timedelta(days=max(1, created_days // max(1, len(path))) if created_days else 1)

        # ---- 过程记录：已合作客户先留一段开发过程（详情页可回看归档），再记合作情况
        main_kind = "合作" if coop_status == "已合作" else "开发"
        plan = []
        if coop_status == "已合作":
            plan.extend([("开发", k) for k in range(2)])
        plan.extend([(main_kind, j) for j in range(records_by_stage[stage])])
        total = len(plan)
        for n, (kind, j) in enumerate(plan):
            # 记录时间从建档后向今天均分，避免出现“刚建档就有 5 条记录”
            span = max(1, created_days - 1)
            off = max(0, created_days - int(span * (n + 1) / (total + 1)))
            ft = days_ago(off, 10 + (idx + n) % 6, 20 + (idx * 3 + n * 7) % 35)
            if ft < created_at:
                ft = created_at + timedelta(hours=2 + n)
            slot = idx + n
            if kind == "合作":
                opening = coop_openings[slot % len(coop_openings)]
                method = coop_methods[slot % len(coop_methods)]
                feedback = coop_feedbacks[slot % len(coop_feedbacks)]
                result = ["正常出货", "货量提升", "出现异常", "货量下滑"][slot % 4]
                objection = coop_objections[slot % len(coop_objections)]
                plan_text = coop_plans[slot % len(coop_plans)]
            else:
                pool = dev_openings if j == 0 else dev_follows
                methods = dev_open_methods if j == 0 else dev_follow_methods
                opening = pool[slot % len(pool)]
                method = methods[slot % len(methods)]
                feedback = dev_feedbacks[slot % len(dev_feedbacks)]
                result = ["未接通", "已接通待跟进", "需求确认中", "已报价待回复", "暂无进展"][slot % 5]
                objection = dev_objections[slot % len(dev_objections)]
                plan_text = dev_plans[slot % len(dev_plans)]
            content = opening.format(company=company, contact=contact)
            nxt = None
            if n == total - 1 and stage not in CLOSED_STAGES:
                nxt = (ft + timedelta(days=7)).strftime("%Y-%m-%d 10:00:00")
            conn.execute(
                """INSERT INTO followups(customer_id,user_id,kind,follow_time,method,content,feedback,result,
                                         objection,next_plan,next_follow_at,created_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                (cid, owner_id, kind, dt_str(ft), method, content, feedback, result, objection, plan_text,
                 nxt, dt_str(ft + timedelta(minutes=3))),
            )
        last = conn.execute("SELECT MAX(follow_time) FROM followups WHERE customer_id=?", (cid,)).fetchone()[0]
        # 待跟进时间：未合作客户排开发动作，已合作客户排合作回访；留出逾期/今日/未来的组合
        next_set = None
        if stage not in CLOSED_STAGES:
            if idx % 5 == 0:
                next_set = days_ago(2, 9, 30).strftime("%Y-%m-%d %H:%M:%S")
            elif idx % 5 == 1:
                next_set = now().strftime("%Y-%m-%d 16:00:00")
            elif idx % 5 == 2:
                next_set = (now() + timedelta(days=2)).strftime("%Y-%m-%d 10:00:00")
            elif idx % 5 == 3:
                next_set = (now() + timedelta(days=6)).strftime("%Y-%m-%d 14:00:00")
            else:
                next_set = (now() + timedelta(days=9)).strftime("%Y-%m-%d 11:00:00")
        conn.execute("UPDATE customers SET last_follow_at=?, next_follow_at=?, updated_at=? WHERE id=?",
                     (last, next_set, dt_str(created_at), cid))

        conn.execute(
            "INSERT INTO audit_logs(actor_id,action,entity_type,entity_id,detail,ip,created_at) VALUES (?,?,?,?,?,?,?)",
            (owner_id, "create_customer", "customer", cid, json.dumps({"company": company}, ensure_ascii=False),
             "seed", dt_str(created_at)),
        )

    # One historical transfer: develop -> hand over within the same team.
    transfer_company = "Summit Retail Group"
    cid = customer_ids[transfer_company]
    old_owner = user_ids["sales2"]
    new_owner = user_ids["sales1"]
    transferred_at = days_ago(12, 14, 20)
    conn.execute("UPDATE customers SET owner_id=?, original_developer_id=?, team_id=?, updated_at=? WHERE id=?",
                 (new_owner, old_owner, team1, dt_str(transferred_at), cid))
    conn.execute(
        "INSERT INTO customer_transfers(customer_id,from_owner_id,to_owner_id,operator_id,reason,transferred_at) VALUES (?,?,?,?,?,?)",
        (cid, old_owner, new_owner, user_ids[ADMIN_USERNAME], "管理员调整为李娜跟进，原开发人保留", dt_str(transferred_at)),
    )
    conn.execute(
        "INSERT INTO audit_logs(actor_id,action,entity_type,entity_id,detail,ip,created_at) VALUES (?,?,?,?,?,?,?)",
        (user_ids[ADMIN_USERNAME], "transfer_customer", "customer", cid,
         '{"from":"王强","to":"李娜","reason":"管理员调整"}', "seed", dt_str(transferred_at)),
    )

    # Two customers still sit with the disabled ex-employee, ready for the
    # "离职员工客户回收" flow in 团队管理.
    for company, owner in (("Urban Style Wholesale", "sales_old"), ("Northern Lights Seafood", "sales_old")):
        conn.execute("UPDATE customers SET owner_id=?, original_developer_id=? WHERE id=?",
                     (user_ids[owner], user_ids[owner], customer_ids[company]))

    # Tasks
    task_samples = [
        ("回访 Pacific Bridge 确认本月订舱量", "确认客户本月美西整柜计划及是否需要锁价。", "Pacific Bridge Logistics", "sales1", 0, "10:00:00", "待处理"),
        ("整理 Golden Gate 报价方案", "根据客户上周提供的货量准备阶梯报价。", "Golden Gate Freight Inc.", "sales1", 0, "15:30:00", "待处理"),
        ("联系 Evergreen 确认清关资料", "核对客户进口商信息及 ISF 申报资料。", "Evergreen Home Goods", "sales3", 0, "17:00:00", "待处理"),
        ("跟进 Skyline 试单结果", "客户承诺本周反馈试单体验。", "Skyline E-commerce", "sales3", -2, "11:00:00", "待处理"),
        ("回访 United Trans 暂缓客户", "了解客户新的出货节奏，判断是否恢复跟进。", "United Trans Logistics", "sales2", -1, "14:30:00", "待处理"),
        ("准备 Summit 视频会议材料", "介绍美东海派方案及旺季舱位保障。", "Summit Retail Group", "sales1", 1, "10:00:00", "待处理"),
        ("发送 Coastal Kitchenware 公司介绍", "附上美线案例和客户评价。", "Coastal Kitchenware", "sales3", 2, "11:30:00", "待处理"),
        ("拜访 AMZ Supply Chain", "按客户时间上门沟通年度合作框架。", "AMZ Supply Chain LLC", "sales1", 4, "14:00:00", "待处理"),
        ("跟进 Bright Future 报价反馈", "客户内部评审报价，需在周五前确认。", "Bright Future Imports", "sales1", 6, "16:00:00", "待处理"),
        ("提交 Blue Horizon 年度复盘", "整理全年出货数据及明年舱位建议。", "Blue Horizon Forwarding", "sales4", -3, "10:00:00", "已完成"),
        ("Northern Lights 首单资料归档", "完成客户建档及首单跟进记录。", "Northern Lights Seafood", "sales_old", -5, "09:30:00", "已完成"),
        ("补充 West Coast Auto 客户画像", "补齐客户行业、货值与决策人角色。", "West Coast Auto Group", "sales2", 3, "17:00:00", "待处理"),
        ("取消的旧任务示例", "客户已指定其他货代，任务取消。", "Harbor Point Trading", "sales3", -4, "12:00:00", "已取消"),
    ]
    for i, (title, desc, company, owner, day_off, clock, status) in enumerate(task_samples):
        due = (now() + timedelta(days=day_off)).strftime("%Y-%m-%d ") + clock
        created_at = days_ago(max(1, 8 - i), 9, 10)
        completed_at = None
        if status == "已完成":
            completed_at = days_ago(1, 16, 20).strftime("%Y-%m-%d %H:%M:%S")
        conn.execute(
            """INSERT INTO tasks(title,description,customer_id,owner_id,created_by,due_at,status,completed_at,created_at,updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (title, desc, customer_ids.get(company), user_ids[owner], user_ids[ADMIN_USERNAME],
             due, status, completed_at, dt_str(created_at), dt_str(created_at)),
        )

    # ------------------------------------------------------------------
    # 报价记录：货代销售的核心动作，详情页展示报价历史与有效期状态
    # ------------------------------------------------------------------
    quote_samples = [
        # company, container, carrier, freight, surcharge, transit_days, from_days_ago, until_days_ago(负数=未来), status
        ("Pacific Bridge Logistics", "40HQ", "MATSON", 3850, "THC/文件/AMS 另计", 16, 12, -5, "已接受"),
        ("Pacific Bridge Logistics", "40HQ", "COSCO", 3620, "含目的港 THC", 22, 40, 12, "已过期"),
        ("Starline Logistics", "40HQ", "MATSON", 3760, "含拖车至长滩仓", 15, 8, -10, "已接受"),
        ("Starline Logistics", "45HQ", "ONE", 4180, "旺季附加费 PSS 另计", 18, 8, -10, "待回复"),
        ("Alpha Sports Nutrition", "40HQ", "MATSON", 3920, "含目的港派送", 17, 5, -12, "已接受"),
        ("Blue Horizon Forwarding", "40HQ", "MSC", 3480, "含目的港清关", 26, 15, -8, "已接受"),
        ("Golden Gate Freight Inc.", "40HQ", "CMA CGM", 3290, "不含目的港费用", 24, 6, -9, "待回复"),
        ("AMZ Supply Chain LLC", "40HQ", "ZIM", 3710, "含 48 小时放舱服务", 20, 3, -14, "待回复"),
        ("Evergreen Home Goods", "40HQ", "COSCO", 3350, "含芝加哥内陆拖车", 28, 9, -6, "待回复"),
        ("Pioneer Auto Parts", "40HQ", "HAPAG-LLOYD", 3420, "含目的地仓储 7 天", 25, 20, 4, "已拒绝"),
        ("Skyline E-commerce", "40HQ", "ZIM", 3980, "DDP 含税报价", 21, 7, -7, "已接受"),
        ("Northern Lights Seafood", "40RF", "ONE", 6850, "含冷柜插电与冷库", 19, 11, -3, "待回复"),
        ("Pacific Coast Furniture", "45HQ", "MATSON", 4480, "超重附加费另计", 16, 4, -11, "待回复"),
        ("Redwood Outdoor Gear", "40HQ", "COSCO", 3560, "含丹佛派送", 27, 18, 6, "已过期"),
        ("Bright Future Imports", "空运", "", 5.6, "USD/KG，含燃油与安检", 5, 2, -4, "待回复"),
        ("Summit Retail Group", "40HQ", "MATSON", 3790, "含西雅图预约派送", 15, 10, -5, "已接受"),
    ]
    for i, (company, container, carrier, freight, surcharge, transit, from_ago, until_ago, status) in enumerate(quote_samples):
        cid = customer_ids.get(company)
        item = next((c for c in companies if c["company"] == company), None)
        if not cid or item is None:
            continue
        lane, pol, pod = routes[item["route"]]
        mode = "空运 AIR" if container == "空运" else (
            "拼箱 LCL" if container in ("散货 CBM",) else (
                "冷藏" if container.endswith("RF") else "整柜 FCL"))
        created = days_ago(from_ago, 11, 10 + i % 40)
        valid_from = days_ago(from_ago, 0, 0).strftime("%Y-%m-%d")
        valid_until = days_ago(until_ago, 23, 59).strftime("%Y-%m-%d")
        conn.execute(
            """INSERT INTO quotes(customer_id,quote_no,lane,pol,pod,service_mode,container_type,carrier,
                       ocean_freight,currency,surcharge,transit_days,valid_from,valid_until,status,remark,
                       created_by,created_at,updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                cid, f"Q{now().year}-{1000 + i:04d}", lane, pol, pod, mode,
                container, carrier, freight, "USD", surcharge, transit,
                valid_from, valid_until, status,
                "报价依据当期舱位与汇率，最终以订舱确认件为准。",
                user_ids[item["owner"]], dt_str(created), dt_str(created),
            ),
        )

    # ------------------------------------------------------------------
    # 出货记录：订舱 → 放舱 → 开船 → 到港 → 签收，展示真实在途与历史
    # ------------------------------------------------------------------
    shipment_samples = [
        # company, booking, bl, carrier, vessel, container, qty, etd_days_ago, eta_days_ago(负=未来), status, gp
        ("Pacific Bridge Logistics", "BK2026-08801", "MATU2481937", "MATSON", "MATSON OAHU 052E", "40HQ", 3, 26, 10, "已到港", 4200),
        ("Pacific Bridge Logistics", "BK2026-09120", "MATU2492118", "MATSON", "MATSON LANAI 055E", "40HQ", 2, 9, -5, "已开船", 2800),
        ("Starline Logistics", "BK2026-08814", "ONEY7721904", "ONE", "ONE COMMITMENT 041E", "40HQ", 4, 30, 14, "已签收", 5100),
        ("Starline Logistics", "BK2026-09132", "COSU6318827", "COSCO", "COSCO SHIPPING ARIES 023E", "40HQ", 3, 7, -9, "已开船", 3600),
        ("Alpha Sports Nutrition", "BK2026-08842", "ZIMU2847731", "ZIM", "ZIM SAN DIEGO 031E", "45HQ", 2, 35, 18, "已签收", 3900),
        ("Alpha Sports Nutrition", "BK2026-09150", "MATU2493766", "MATSON", "MATSON MAUI 058E", "40HQ", 3, 5, -11, "已开船", 4800),
        ("Blue Horizon Forwarding", "BK2026-08866", "MSCU4471829", "MSC", "MSC TIANJIN 112E", "40HQ", 2, 40, 20, "已签收", 2900),
        ("Golden Gate Freight Inc.", "BK2026-09103", "CMAU8820147", "CMA CGM", "CMA CGM BENJAMIN FRANKLIN 087E", "40HQ", 1, 12, -7, "已放舱", 1450),
        ("AMZ Supply Chain LLC", "BK2026-09118", "ZIMU2915840", "ZIM", "ZIM CHICAGO 044E", "45HQ", 2, 4, -14, "已放舱", 2600),
        ("Skyline E-commerce", "BK2026-08875", "ONEY7690332", "ONE", "ONE HARMONY 038E", "40HQ", 2, 22, 6, "已到港", 3100),
        ("Pioneer Auto Parts", "BK2026-08890", "HLCU4471023", "HAPAG-LLOYD", "HL PROSPERITY 061E", "40HQ", 2, 28, 11, "已到港", 2400),
        ("Evergreen Home Goods", "BK2026-09141", "COSU6380219", "COSCO", "COSCO SHIPPING GEMINI 031E", "20GP", 4, 6, -16, "已开船", 1900),
        ("Northern Lights Seafood", "BK2026-09127", "ONEY7754108", "ONE", "ONE MISSION 047E", "40RF", 1, 8, -3, "已开船", 2200),
        ("Summit Retail Group", "BK2026-08858", "MATU2479022", "MATSON", "MATSON KAUAI 050E", "40HQ", 2, 18, 2, "已到港", 2750),
        ("Pacific Coast Furniture", "BK2026-09162", "MATU2494210", "MATSON", "MATSON OAHU 056E", "45HQ", 1, 3, -18, "已订舱", 1180),
        ("Crescent Moon Apparel", "BK2026-09107", "CMAU8843021", "CMA CGM", "CMA CGM RIVOLI 091E", "散货 CBM", 18, 10, -4, "已开船", 980),
        ("Global Reach Express", "BK2026-08833", "COSU6304471", "COSCO", "COSCO SHIPPING ARIES 020E", "40HQ", 3, 45, 26, "已签收", 3300),
        ("Redwood Outdoor Gear", "BK2026-09155", "HLCU4490374", "HAPAG-LLOYD", "HL SURABAYA 064E", "40HQ", 1, 2, -19, "已订舱", 760),
    ]
    for i, (company, booking, bl, carrier, vessel, container, qty, etd_ago, eta_ago, status, gp) in enumerate(shipment_samples):
        cid = customer_ids.get(company)
        item = next((c for c in companies if c["company"] == company), None)
        if not cid or item is None:
            continue
        lane, pol, pod = routes[item["route"]]
        mode = "拼箱 LCL" if container == "散货 CBM" else ("冷藏" if container.endswith("RF") else "整柜 FCL")
        etd = days_ago(etd_ago, 9, 0).strftime("%Y-%m-%d")
        eta = days_ago(eta_ago, 9, 0).strftime("%Y-%m-%d")
        stamp = dt_str(days_ago(max(1, etd_ago + 2), 15, 0))
        conn.execute(
            """INSERT INTO shipments(customer_id,booking_no,bl_no,carrier,vessel_voyage,pol,pod,service_mode,
                       container_type,container_qty,etd,eta,status,gp_amount,currency,remark,created_by,created_at,updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                cid, booking, bl, carrier, vessel, pol, pod, mode,
                container, qty, etd, eta, status, gp, "USD",
                "订舱确认件已同步客户，目的港费用按报价单结算。",
                user_ids[item["owner"]], stamp, stamp,
            ),
        )

    conn.commit()
