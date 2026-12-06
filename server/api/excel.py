"""Excel template, validated preview/confirm import and scoped export."""
from __future__ import annotations

import base64
import binascii
import io
import json
import re
import uuid
from datetime import datetime
from urllib.parse import quote

try:  # openpyxl is the only third-party dependency; fail only on Excel routes.
    from openpyxl import Workbook, load_workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation
    HAS_OPENPYXL = True
except Exception:  # pragma: no cover - exercised only on bare Python installs
    Workbook = load_workbook = None
    Alignment = Border = Font = PatternFill = Side = None
    get_column_letter = DataValidation = None
    HAS_OPENPYXL = False


def _require_openpyxl():
    if not HAS_OPENPYXL:
        raise ApiError("服务器缺少 openpyxl 依赖，请执行 pip install -r requirements.txt 后重启", 500, "excel_dependency_missing")

from ..config import (
    CARRIERS,
    CLOSED_STAGES,
    COOP_HEALTH,
    COOPERATION_STATUSES,
    CUSTOMER_LEVELS,
    CUSTOMER_TYPES,
    INCOTERMS,
    PAYMENT_TERMS,
    PROFILE_CUSTOM_KEY,
    PROFILE_FIELDS,
    STAGE_GROUP,
    STAGES,
    VALUE_SERVICES,
    VOLUME_UNITS,
    now,
    today,
)
from ..database import audit, insert_customer
from ..permissions import assignable_users, ensure_owner_allowed, customer_scope, require_permission
from ..routing import Response, route
from ..utils import (
    EMAIL_RE,
    ApiError,
    customer_type,
    normalize_company,
    normalize_phone,
    parse_dt,
    text,
    valid_email,
)
from .customers import CUSTOMER_SELECT, customer_query, serialize_customer

MAX_IMPORT_BYTES = 12 * 1024 * 1024
MAX_IMPORT_ROWS = 1000

TEMPLATE_HEADERS = [
    "公司名称*",
    "客户性质*",
    "合作状态",
    "开发阶段",
    "联系人",
    "职位",
    "联系电话",
    "微信/其他社交联系方式",
    "邮箱",
    "公司官网",
    "公司所在城市",
    "客户来源",
    "客户等级",
    "合作船司",
    "月均货量",
    "货量单位",
    "月均毛利(USD)",
    "贸易条款",
    "付款方式",
    "账期(天)",
    "增值服务",
    "负责人用户名",
    "所属团队",
    "下次跟进时间",
    "备注",
]
# 列号（1 起）供数据校验与单元格写入使用，避免硬编码
COL = {name: idx for idx, name in enumerate(TEMPLATE_HEADERS, start=1)}

FIELD_MAP = {
    "公司名称": "company_name",
    "客户类型": "customer_type",
    "客户性质": "customer_type",
    "合作状态": "cooperation_status",
    "客户状态": "cooperation_status",
    "是否合作": "cooperation_status",
    "合作船司": "carriers",
    "常用船司": "carriers",
    "船司": "carriers",
    "船公司": "carriers",
    "月均货量": "monthly_volume",
    "月货量": "monthly_volume",
    "货量单位": "volume_unit",
    "单位": "volume_unit",
    "月均毛利(USD)": "monthly_gp",
    "月均毛利": "monthly_gp",
    "月毛利": "monthly_gp",
    "贸易条款": "incoterms",
    "条款": "incoterms",
    "付款方式": "payment_term",
    "结算方式": "payment_term",
    "账期(天)": "credit_days",
    "账期": "credit_days",
    "增值服务": "value_services",
    "联系人": "contact_name",
    "职位": "position",
    "联系电话": "phone",
    "微信或其他社交联系方式": "wechat",
    "微信其他社交联系方式": "wechat",
    "微信": "wechat",
    "邮箱": "email",
    "公司官网": "website",
    "公司所在城市": "city",
    "城市": "city",
    "客户来源": "source",
    "来源": "source",
    "客户等级": "level",
    "负责人用户名": "owner_username",
    "负责人": "owner_username",
    "所属团队": "team_name",
    "团队": "team_name",
    "开发阶段": "stage",
    "阶段": "stage",
    "下次跟进时间": "next_follow_at",
    "下次跟进": "next_follow_at",
    "备注": "remark",
}

if HAS_OPENPYXL:  # 缺少依赖时只在 Excel 路由报错，不影响其他接口
    HEADER_FILL = PatternFill("solid", fgColor="1E3A5F")
    HEADER_FONT = Font(color="FFFFFF", bold=True, size=11)
    TITLE_FONT = Font(color="0F172A", bold=True, size=14)
    THIN = Side(style="thin", color="D9E2EC")
    BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
else:  # pragma: no cover - exercised only on bare Python installs
    HEADER_FILL = HEADER_FONT = TITLE_FONT = THIN = BORDER = None


def _normalize_header(value) -> str:
    s = str(value or "").strip().replace("*", "").replace(" ", "").replace("\n", "")
    s = s.replace("（", "(").replace("）", ")")
    return s


def _parse_headers(ws):
    header_row = None
    headers = {}
    for row_idx in range(1, min(ws.max_row, 20) + 1):
        values = [ws.cell(row=row_idx, column=c).value for c in range(1, ws.max_column + 1)]
        normalized = [_normalize_header(v) for v in values]
        if "公司名称" in normalized:
            header_row = row_idx
            for idx, h in enumerate(normalized, start=1):
                key = FIELD_MAP.get(h) or FIELD_MAP.get(h.upper())
                if key:
                    headers[key] = idx
            break
    if not header_row:
        raise ApiError("未找到表头。请使用系统提供的标准模板，并保留“公司名称*”和“客户性质*”列")
    for required, label in (("company_name", "公司名称"), ("customer_type", "客户性质")):
        if required not in headers:
            raise ApiError(f"模板缺少必填列：{label}")
    return header_row, headers


def _cell_value(ws, row_idx, col_idx):
    if not col_idx:
        return None
    return ws.cell(row=row_idx, column=col_idx).value


def _to_string(value, max_len=200):
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()[:max_len]


def _split_cells(value) -> list[str]:
    """把 Excel 单元格里的多选值拆开（支持中英文逗号、分号、斜杠）。"""
    if value is None:
        return []
    raw = str(value)
    for sep in ("，", ";", "；", "/", "、"):
        raw = raw.replace(sep, ",")
    return [v.strip() for v in raw.split(",") if v.strip()]


def _load_duplicate_index(conn, principal):
    scope, params = customer_scope(principal, "c")
    rows = conn.execute(
        f"""SELECT c.id, c.code, c.company_name, c.phone, c.email, c.owner_id, u.name AS owner_name
            FROM customers c LEFT JOIN users u ON u.id=c.owner_id
            WHERE c.deleted_at IS NULL AND {scope}""",
        params,
    ).fetchall()
    by_company = {}
    by_phone = {}
    by_email = {}
    for r in rows:
        ck = normalize_company(r["company_name"])
        if ck:
            by_company[ck] = r
        pk = normalize_phone(r["phone"])
        if len(pk) >= 7:
            by_phone[pk] = r
        ek = (r["email"] or "").strip().lower()
        if ek:
            by_email[ek] = r
    return {"company": by_company, "phone": by_phone, "email": by_email}


def _find_duplicate(index, data) -> list[str]:
    reasons = []
    key = normalize_company(data.get("company_name", ""))
    if key and key in index["company"]:
        r = index["company"][key]
        reasons.append(f"公司名称与系统中客户「{r['company_name']}」({r['code']}) 重复")
    phone = normalize_phone(data.get("phone", ""))
    if len(phone) >= 7 and phone in index["phone"]:
        r = index["phone"][phone]
        reasons.append(f"电话与系统中客户「{r['company_name']}」({r['code']}) 重复")
    email = (data.get("email") or "").strip().lower()
    if email and email in index["email"]:
        r = index["email"][email]
        reasons.append(f"邮箱与系统中客户「{r['company_name']}」({r['code']}) 重复")
    return reasons


def _validate_row(conn, principal, raw, index, seen):
    errors = []
    data = {}
    company = _to_string(raw.get("company_name"), 200)
    if not company:
        errors.append("公司名称不能为空")
    data["company_name"] = company
    ctype = _to_string(raw.get("customer_type"), 20)
    if not ctype:
        errors.append("客户性质不能为空")
    elif ctype not in CUSTOMER_TYPES:
        errors.append("客户性质只能是：" + "、".join(CUSTOMER_TYPES))
    data["customer_type"] = ctype
    for key, label, limit in (
        ("contact_name", "联系人", 80),
        ("position", "职位", 80),
        ("phone", "联系电话", 50),
        ("wechat", "微信/其他社交联系方式", 100),
        ("website", "公司官网", 200),
        ("city", "公司所在城市", 80),
        ("source", "客户来源", 100),
        ("remark", "备注", 5000),
    ):
        data[key] = _to_string(raw.get(key), limit)
    email = _to_string(raw.get("email"), 120)
    if email and not EMAIL_RE.match(email):
        errors.append("邮箱格式不正确")
    data["email"] = email
    level = _to_string(raw.get("level"), 10) or "普通"
    if level not in CUSTOMER_LEVELS:
        errors.append("客户等级只能是“普通”或“重点”")
    data["level"] = level
    stage_value = _to_string(raw.get("stage"), 20) or "待联系"
    if stage_value not in STAGES:
        errors.append("开发阶段不在系统内置阶段中，可选：" + "、".join(STAGES))
    # 合作状态与开发阶段必须匹配：未填则由阶段推导，填错则明确指出可选阶段
    status_value = _to_string(raw.get("cooperation_status"), 10)
    if status_value and status_value not in COOPERATION_STATUSES:
        errors.append("合作状态只能是：" + "、".join(COOPERATION_STATUSES))
    elif not status_value:
        status_value = STAGE_GROUP.get(stage_value, "未合作")
    elif stage_value in STAGES and STAGE_GROUP[stage_value] != status_value:
        allowed = [x for x, g in STAGE_GROUP.items() if g == status_value]
        errors.append(f"「{status_value}」客户的开发阶段只能是：" + "、".join(allowed))
    data["cooperation_status"] = status_value
    data["stage"] = stage_value
    data["coop_health"] = _to_string(raw.get("coop_health"), 10)
    if status_value == "未合作":
        data["coop_health"] = ""
    elif data["coop_health"] and data["coop_health"] not in COOP_HEALTH:
        errors.append("合作健康度只能是：" + "、".join(COOP_HEALTH))
    # ---- 商务与结算字段（缺省允许，填错则报错，避免脏数据进入统计口径）----
    for key, label, allowed in (
        ("volume_unit", "货量单位", VOLUME_UNITS),
        ("incoterms", "贸易条款", INCOTERMS),
        ("payment_term", "付款方式", PAYMENT_TERMS),
    ):
        value = _to_string(raw.get(key), 30)
        if value and value not in allowed:
            errors.append(f"{label}只能是：" + "、".join(allowed))
        if key == "volume_unit":
            data[key] = value or "TEU"
        else:
            data[key] = value
    for key, label, allowed in (
        ("carriers", "合作船司", CARRIERS),
        ("value_services", "增值服务", VALUE_SERVICES),
    ):
        values = _split_cells(raw.get(key))
        bad = [v for v in values if v not in allowed]
        if bad:
            errors.append(f"{label}包含未知取值：{'、'.join(bad)}")
        data[key] = ",".join(values)
    for key, label, maximum in (
        ("monthly_volume", "月均货量", 10_000_000),
        ("monthly_gp", "月均毛利", 100_000_000),
        ("credit_days", "账期天数", 365),
    ):
        raw_value = raw.get(key)
        if raw_value in (None, ""):
            data[key] = 0
            continue
        try:
            value = float(str(raw_value).replace(",", "").strip())
            if value < 0 or value > maximum:
                raise ValueError
            data[key] = value if key != "credit_days" else int(value)
        except (TypeError, ValueError):
            errors.append(f"{label}必须是 0-{maximum} 之间的数字")
            data[key] = 0
    next_dt = None
    if raw.get("next_follow_at") not in (None, ""):
        try:
            next_dt = parse_dt(raw.get("next_follow_at"), "下次跟进时间")
            if next_dt and next_dt.year < 2000:
                errors.append("下次跟进时间格式不正确")
        except ApiError as exc:
            errors.append(exc.message)
    data["next_follow_at"] = next_dt.strftime("%Y-%m-%d %H:%M:%S") if next_dt else None
    owner_username = _to_string(raw.get("owner_username"), 50)
    owner = None
    if owner_username:
        owner_row = conn.execute(
            "SELECT u.*, t.name AS team_name FROM users u LEFT JOIN teams t ON t.id=u.team_id WHERE u.username=? AND u.deleted_at IS NULL",
            (owner_username,),
        ).fetchone()
        if not owner_row:
            errors.append(f"负责人用户名「{owner_username}」不存在")
        else:
            try:
                owner = ensure_owner_allowed(conn, principal, owner_row["id"])
            except ApiError as exc:
                errors.append(f"负责人「{owner_username}」不可分配：{exc.message}")
    else:
        owner = ensure_owner_allowed(conn, principal, principal.id)
    data["owner_id"] = owner["id"] if owner else None
    data["owner_name"] = owner["name"] if owner else ""
    team_name = _to_string(raw.get("team_name"), 50)
    if team_name:
        if not owner:
            errors.append("填写所属团队时必须同时填写合法负责人")
        elif (owner["team_name"] or "") != team_name:
            errors.append(f"所属团队与负责人所属团队不一致（应为 {owner['team_name'] or '未分配'}）")
    data["team_name"] = team_name
    if not errors:
        dup = _find_duplicate(index, data)
        seen_company = seen.setdefault("company", {})
        seen_phone = seen.setdefault("phone", {})
        seen_email = seen.setdefault("email", {})
        row_no = raw.get("_row_number")
        seen_key = normalize_company(company)
        if seen_key and seen_key in seen_company:
            dup.append(f"与模板内第 {seen_company[seen_key]} 行公司名称重复")
        phone_key = normalize_phone(data.get("phone", ""))
        if len(phone_key) >= 7 and phone_key in seen_phone:
            dup.append(f"与模板内第 {seen_phone[phone_key]} 行电话重复")
        email_key = (data.get("email") or "").strip().lower()
        if email_key and email_key in seen_email:
            dup.append(f"与模板内第 {seen_email[email_key]} 行邮箱重复")
        if seen_key:
            seen_company[seen_key] = row_no
        if len(phone_key) >= 7:
            seen_phone[phone_key] = row_no
        if email_key:
            seen_email[email_key] = row_no
        if dup:
            return {"status": "duplicate", "reasons": dup, "data": data}
    return {"status": "error" if errors else "ok", "reasons": errors, "data": data}


def _xlsx_response(wb: Workbook, filename: str) -> Response:
    bio = io.BytesIO()
    wb.save(bio)
    ascii_name = filename.encode("ascii", "ignore").decode() or "export.xlsx"
    quoted = quote(filename)
    return Response(
        raw=bio.getvalue(),
        status=200,
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quoted}",
            "Cache-Control": "no-store",
        },
    )


def _style_header(ws, headers, widths):
    for idx, (header, width) in enumerate(zip(headers, widths), start=1):
        cell = ws.cell(row=1, column=idx, value=header)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = BORDER
        ws.column_dimensions[get_column_letter(idx)].width = width
    ws.row_dimensions[1].height = 30
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}1"


def _build_template(conn, principal) -> Workbook:
    wb = Workbook()
    ws = wb.active
    ws.title = "客户数据"
    _style_header(
        ws,
        TEMPLATE_HEADERS,
        [28, 10, 10, 12, 12, 14, 18, 22, 24, 28, 16, 14, 10, 22, 10, 10, 14, 10, 10, 10, 24, 14, 14, 20, 32],
    )
    dv_type = DataValidation(type="list", formula1='"' + ",".join(CUSTOMER_TYPES) + '"', allow_blank=False,
                              error="客户性质必须是：" + "、".join(CUSTOMER_TYPES))
    dv_level = DataValidation(type="list", formula1='"普通,重点"', allow_blank=True)
    dv_status = DataValidation(type="list", formula1='"' + ",".join(COOPERATION_STATUSES) + '"', allow_blank=True,
                               error="合作状态只能是：" + "、".join(COOPERATION_STATUSES))
    dv_unit = DataValidation(type="list", formula1='"' + ",".join(VOLUME_UNITS) + '"', allow_blank=True)
    dv_inc = DataValidation(type="list", formula1='"' + ",".join(INCOTERMS) + '"', allow_blank=True)
    dv_pay = DataValidation(type="list", formula1='"' + ",".join(PAYMENT_TERMS) + '"', allow_blank=True)
    dv_stage = DataValidation(type="list", formula1='"' + ",".join(STAGES) + '"', allow_blank=True)
    for dv in (dv_type, dv_level, dv_status, dv_unit, dv_inc, dv_pay, dv_stage):
        ws.add_data_validation(dv)
    dv_type.add("B2:B1001")
    dv_status.add("C2:C1001")
    dv_stage.add("D2:D1001")
    dv_level.add("M2:M1001")
    dv_unit.add("P2:P1001")
    dv_inc.add("R2:R1001")
    dv_pay.add("S2:S1001")
    for row in ws.iter_rows(min_row=2, max_row=1001, max_col=len(TEMPLATE_HEADERS)):
        for cell in row:
            cell.border = BORDER

    info = wb.create_sheet("填写说明")
    info.column_dimensions["A"].width = 22
    info.column_dimensions["B"].width = 92
    info["A1"] = "国际物流CRM 客户导入模板 · 填写说明"
    info["A1"].font = TITLE_FONT
    info.merge_cells("A1:B1")
    rules = [
        ("必填字段", "公司名称、客户性质。客户性质只有两类：" + "、".join(CUSTOMER_TYPES) + "。"),
        ("客户编号", "由系统自动生成，无需填写。"),
        ("合作状态", "未合作 / 已合作。不填时按开发阶段自动推导；已合作客户的阶段只能是试单中、稳定合作、暂停合作、已终止。"),
        ("开发阶段", "可选：" + "、".join(STAGES) + "；不填默认为“待联系”。未合作客户跟开发过程，已合作客户跟合作情况。"),
        ("客户等级", "可选“普通”或“重点”，不填默认为普通。"),
        ("客户画像", "模板不包含画像列（直客与同行的画像字段不同）。导入后在客户详情页“客户画像”中按性质补充。"),
        ("商务字段", "合作船司（可多值）、月均货量/单位、月均毛利（USD）、贸易条款、付款方式、账期、增值服务（可多值）。"
                     "多值用英文或中文逗号分隔，例如“MATSON,COSCO”“报关,拖车”。"),
        ("货量单位", "可选：" + "、".join(VOLUME_UNITS) + "，不填默认 TEU；货量按单位分别汇总，不做跨单位折算。"),
        ("负责人", "填写系统登录账号（用户名），不是姓名。业务账户只能填写自己（或留空）；管理员可填写任一启用账号。"),
        ("所属团队", "可选。若填写，必须与负责人所属团队一致。"),
        ("下次跟进时间", "支持 2026-11-01、2026/11/01 14:30 等格式，建议使用 YYYY-MM-DD HH:MM。"),
        ("重复识别", "系统按公司名称优先，并结合电话、邮箱判断疑似重复客户。预览时会明确提示，由您决定跳过或继续导入，不会静默创建重复数据。"),
        ("数据范围", "业务账户导入的客户自动归属本人，重复检查也只在本人客户中进行；管理员可按负责人导入并在全部客户中查重。"),
        ("操作流程", "下载模板 → 填写 → 在“客户管理 → Excel 导入”上传 → 查看预览与重复提示 → 确认导入。"),
        ("示例", "公司名称：Pacific Bridge Logistics；客户性质：同行；合作状态：已合作；开发阶段：稳定合作；"
                 "合作船司：MATSON；月均货量：45；单位：TEU；月均毛利：6200；负责人用户名：" + principal.user["username"]),
    ]
    for i, (label, content) in enumerate(rules, start=3):
        info.cell(row=i, column=1, value=label).font = Font(bold=True, color="1E3A5F")
        c = info.cell(row=i, column=2, value=content)
        c.alignment = Alignment(wrap_text=True, vertical="top")
        c.border = BORDER
        info.row_dimensions[i].height = 40

    users = wb.create_sheet("可分配负责人")
    _style_header(users, ["用户名", "姓名", "角色", "所属团队"], [18, 16, 14, 20])
    role_labels = {"admin": "管理员", "staff": "业务账户"}
    for i, u in enumerate(assignable_users(conn, principal), start=2):
        users.cell(row=i, column=1, value=u["username"])
        users.cell(row=i, column=2, value=u["name"])
        users.cell(row=i, column=3, value=role_labels.get(u["role"], u["role"]))
        users.cell(row=i, column=4, value=u["team_name"] or "")

    ref = wb.create_sheet("取值参考")
    _style_header(ref, ["字段", "可选值"], [22, 90])
    refs = [
        ("客户性质", "、".join(CUSTOMER_TYPES)),
        ("合作状态", "、".join(COOPERATION_STATUSES)),
        ("开发阶段（未合作）", "、".join(x for x in STAGES if STAGE_GROUP[x] == "未合作")),
        ("开发阶段（已合作）", "、".join(x for x in STAGES if STAGE_GROUP[x] == "已合作")),
        ("合作健康度", "、".join(COOP_HEALTH)),
        ("客户等级", "、".join(CUSTOMER_LEVELS)),
        ("合作船司", "、".join(CARRIERS)),
        ("贸易条款", "、".join(INCOTERMS)),
        ("付款方式", "、".join(PAYMENT_TERMS)),
        ("货量单位", "、".join(VOLUME_UNITS)),
        ("增值服务", "、".join(VALUE_SERVICES)),
    ]
    for i, (label, content) in enumerate(refs, start=2):
        ref.cell(row=i, column=1, value=label)
        cell = ref.cell(row=i, column=2, value=content)
        cell.alignment = Alignment(wrap_text=True, vertical="top")
    return wb


@route("GET", r"/api/customers/import/template", description="下载客户导入模板")
def download_template(ctx):
    require_permission(ctx.user, "customer_import", "当前业务账户未被授予“Excel 导入”权限")
    _require_openpyxl()
    wb = _build_template(ctx.conn, ctx.user)
    date = now().strftime("%Y%m%d")
    return _xlsx_response(wb, f"国际物流CRM客户导入模板_{date}.xlsx")


@route("POST", r"/api/customers/import/preview", description="Excel 导入预览")
def preview_import(ctx):
    require_permission(ctx.user, "customer_import", "当前业务账户未被授予“Excel 导入”权限")
    _require_openpyxl()
    d = ctx.json_body()
    filename = text(d.get("filename"), "文件名", required=True, max_len=200)
    content = d.get("content_base64") or ""
    if not content:
        raise ApiError("请选择要导入的 Excel 文件")
    try:
        raw = base64.b64decode(content, validate=True)
    except (binascii.Error, ValueError):
        raise ApiError("文件内容读取失败，请重新选择文件")
    if len(raw) > MAX_IMPORT_BYTES:
        raise ApiError("Excel 文件不能超过 12MB")
    if not (filename.lower().endswith(".xlsx") or filename.lower().endswith(".xlsm")):
        raise ApiError("仅支持 .xlsx 格式，请使用系统标准模板")
    try:
        wb = load_workbook(io.BytesIO(raw), data_only=True, read_only=False)
    except Exception:
        raise ApiError("无法打开该 Excel 文件，请确认文件未加密且格式正确")
    ws = wb["客户数据"] if "客户数据" in wb.sheetnames else wb.active
    header_row, headers = _parse_headers(ws)
    data_rows = []
    for row_idx in range(header_row + 1, ws.max_row + 1):
        raw_row = {key: _cell_value(ws, row_idx, col) for key, col in headers.items()}
        if not any(v not in (None, "") for v in raw_row.values()):
            continue
        raw_row["_row_number"] = row_idx
        data_rows.append(raw_row)
    if not data_rows:
        raise ApiError("Excel 中没有可导入的数据行")
    if len(data_rows) > MAX_IMPORT_ROWS:
        raise ApiError(f"单次最多导入 {MAX_IMPORT_ROWS} 行，请分批导入")
    index = _load_duplicate_index(ctx.conn, ctx.user)
    seen = {}
    rows = []
    counts = {"ok": 0, "duplicate": 0, "error": 0}
    for raw_row in data_rows:
        result = _validate_row(ctx.conn, ctx.user, raw_row, index, seen)
        # Detect duplicates inside the uploaded file by phone/email too.
        if result["status"] == "ok":
            data = result["data"]
            phone = normalize_phone(data.get("phone"))
            email = (data.get("email") or "").lower()
            if phone and len(phone) >= 7 and phone in index["phone"]:
                r = index["phone"][phone]
                result = {"status": "duplicate", "data": data,
                          "reasons": [f"电话与系统中客户「{r['company_name']}」({r['code']}) 重复"]}
            elif email and email in index["email"]:
                r = index["email"][email]
                result = {"status": "duplicate", "data": data,
                          "reasons": [f"邮箱与系统中客户「{r['company_name']}」({r['code']}) 重复"]}
        counts[result["status"]] += 1
        rows.append(
            {
                "row_number": raw_row["_row_number"],
                "company_name": result["data"]["company_name"],
                "customer_type": result["data"]["customer_type"],
                "cooperation_status": result["data"].get("cooperation_status", "未合作"),
                "contact_name": result["data"]["contact_name"],
                "phone": result["data"]["phone"],
                "owner_name": result["data"].get("owner_name", ""),
                "stage": result["data"]["stage"],
                "status": result["status"],
                "reasons": result["reasons"],
                "data": result["data"],
            }
        )
    draft_id = uuid.uuid4().hex
    payload = {"filename": filename, "rows": rows, "created_at": now().strftime("%Y-%m-%d %H:%M:%S")}
    ts = now().strftime("%Y-%m-%d %H:%M:%S")
    ctx.conn.execute("DELETE FROM import_drafts WHERE created_at < ?", ((now().replace(hour=0, minute=0) ).strftime("%Y-%m-%d %H:%M:%S"),))
    ctx.conn.execute(
        "INSERT INTO import_drafts(id,user_id,filename,payload,created_at) VALUES (?,?,?,?,?)",
        (draft_id, ctx.user.id, filename, json.dumps(payload, ensure_ascii=False), ts),
    )
    import_id = ctx.conn.execute(
        """INSERT INTO imports(user_id,filename,total_rows,success_rows,failed_rows,duplicate_rows,status,detail,created_at)
           VALUES (?,?,?,?,?,?,?,?,?)""",
        (ctx.user.id, filename, len(rows), counts["ok"], counts["error"], counts["duplicate"], "preview",
         json.dumps({"draft_id": draft_id}, ensure_ascii=False), ts),
    ).lastrowid
    ctx.conn.execute("UPDATE import_drafts SET payload=? WHERE id=?",
                     (json.dumps({**payload, "import_id": import_id}, ensure_ascii=False), draft_id))
    return {
        "ok": True,
        "draft_id": draft_id,
        "import_id": import_id,
        "filename": filename,
        "rows": rows,
        "counts": {"total": len(rows), "ok": counts["ok"], "duplicate": counts["duplicate"], "error": counts["error"]},
        "message": f"已解析 {len(rows)} 行：可导入 {counts['ok']} 行，疑似重复 {counts['duplicate']} 行，数据错误 {counts['error']} 行",
    }


@route("POST", r"/api/customers/import/confirm", description="确认导入客户")
def confirm_import(ctx):
    require_permission(ctx.user, "customer_import", "当前业务账户未被授予“Excel 导入”权限")
    d = ctx.json_body()
    draft_id = text(d.get("draft_id"), "预览编号", required=True, max_len=64)
    duplicate_action = d.get("duplicate_action", "skip")
    if duplicate_action not in ("skip", "import"):
        raise ApiError("重复数据处理方式不正确")
    draft = ctx.conn.execute(
        "SELECT * FROM import_drafts WHERE id=? AND user_id=?", (draft_id, ctx.user.id)
    ).fetchone()
    if not draft:
        raise ApiError("导入预览已失效，请重新上传文件")
    payload = json.loads(draft["payload"])
    rows = payload.get("rows", [])
    import_id = payload.get("import_id")
    index = _load_duplicate_index(ctx.conn, ctx.user)
    ts = now().strftime("%Y-%m-%d %H:%M:%S")
    success = 0
    skipped = 0
    failed = 0
    errors = []
    new_sources = set()
    for row in rows:
        status = row.get("status")
        data = row.get("data") or {}
        if status == "error":
            failed += 1
            errors.append({"row_number": row.get("row_number"), "company_name": data.get("company_name", ""),
                           "reasons": row.get("reasons", [])})
            continue
        # Re-check against the live database right before inserting.
        dup_reasons = _find_duplicate(index, data)
        if status == "duplicate" or dup_reasons:
            if duplicate_action == "skip":
                skipped += 1
                continue
        try:
            owner = ensure_owner_allowed(ctx.conn, ctx.user, data["owner_id"])
        except (ApiError, KeyError):
            failed += 1
            errors.append({"row_number": row.get("row_number"), "company_name": data.get("company_name", ""),
                           "reasons": ["负责人当前不可分配，请重新预览"]})
            continue
        insert_data = {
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
            "profile_json": "{}",
            "carriers": data.get("carriers", ""),
            "monthly_volume": data.get("monthly_volume", 0),
            "volume_unit": data.get("volume_unit", "TEU"),
            "monthly_gp": data.get("monthly_gp", 0),
            "currency": "USD",
            "incoterms": data.get("incoterms", ""),
            "payment_term": data.get("payment_term", ""),
            "credit_days": data.get("credit_days", 0),
            "value_services": data.get("value_services", ""),
            "original_developer_id": owner["id"],
            "owner_id": owner["id"],
            "team_id": owner["team_id"],
            "stage": data.get("stage", "待联系"),
            "next_follow_at": data.get("next_follow_at"),
            "remark": data.get("remark", ""),
            "created_at": ts,
            "created_by": ctx.user.id,
            "updated_at": ts,
        }
        cid = insert_customer(ctx.conn, insert_data)
        ctx.conn.execute(
            "INSERT INTO stage_history(customer_id,from_stage,to_stage,operator_id,changed_at) VALUES (?,?,?,?,?)",
            (cid, None, insert_data["stage"], ctx.user.id, ts),
        )
        if insert_data["source"]:
            new_sources.add(insert_data["source"])
        # Update the duplicate index so duplicate rows inside the same file are
        # handled consistently when the user chose to import them.
        if duplicate_action == "import":
            key = normalize_company(insert_data["company_name"])
            mock = {"id": cid, "code": ctx.conn.execute("SELECT code FROM customers WHERE id=?", (cid,)).fetchone()["code"],
                    "company_name": insert_data["company_name"], "phone": insert_data["phone"],
                    "email": insert_data["email"], "owner_id": insert_data["owner_id"], "owner_name": owner["name"]}
            if key:
                index["company"][key] = mock
            phone = normalize_phone(insert_data["phone"])
            if len(phone) >= 7:
                index["phone"][phone] = mock
            if insert_data["email"]:
                index["email"][insert_data["email"].lower()] = mock
        success += 1
    for source in new_sources:
        if not ctx.conn.execute("SELECT 1 FROM sources WHERE name=?", (source,)).fetchone():
            ctx.conn.execute(
                "INSERT INTO sources(name,active,sort_order,created_at) VALUES (?,1,99,?)", (source, ts)
            )
    detail = {
        "filename": draft["filename"],
        "duplicate_action": duplicate_action,
        "success": success,
        "skipped": skipped,
        "failed": failed,
        "errors": errors[:100],
    }
    if import_id:
        ctx.conn.execute(
            """UPDATE imports SET total_rows=?, success_rows=?, failed_rows=?, duplicate_rows=?, status='committed',
                      detail=?, created_at=? WHERE id=? AND user_id=?""",
            (len(rows), success, failed, skipped, json.dumps(detail, ensure_ascii=False), ts, import_id, ctx.user.id),
        )
    else:
        import_id = ctx.conn.execute(
            """INSERT INTO imports(user_id,filename,total_rows,success_rows,failed_rows,duplicate_rows,status,detail,created_at)
               VALUES (?,?,?,?,?,?,'committed',?,?)""",
            (ctx.user.id, draft["filename"], len(rows), success, failed, skipped,
             json.dumps(detail, ensure_ascii=False), ts),
        ).lastrowid
    ctx.conn.execute("DELETE FROM import_drafts WHERE id=?", (draft_id,))
    audit(ctx.conn, ctx.user.id, "import_customers", "import", import_id,
          {"filename": draft["filename"], "success": success, "skipped": skipped, "failed": failed}, ctx.ip)
    return {
        "ok": True,
        "import_id": import_id,
        "success": success,
        "skipped": skipped,
        "failed": failed,
        "errors": errors[:100],
        "message": f"导入完成：成功 {success} 条，跳过疑似重复 {skipped} 条，失败 {failed} 条",
    }


@route("GET", r"/api/customers/export", description="导出客户 Excel")
def export_customers(ctx):
    require_permission(ctx.user, "customer_export", "当前业务账户未被授予“Excel 导出”权限")
    _require_openpyxl()
    sql, count_sql, params = customer_query(ctx, ctx.user)
    rows = ctx.conn.execute(sql, params).fetchall()
    wb = Workbook()
    ws = wb.active
    ws.title = "客户数据"
    headers = [
        "客户编号", "公司名称", "客户性质", "合作状态", "合作健康度", "客户画像", "合作船司",
        "月均货量", "货量单位", "月均毛利(USD)", "贸易条款", "付款方式", "账期(天)", "增值服务",
        "联系人", "职位", "联系电话", "微信/其他社交联系方式", "邮箱", "公司官网", "公司所在城市",
        "客户来源", "客户等级", "原始开发人", "当前负责人", "所属团队", "开发阶段",
        "最近跟进时间", "下次跟进时间", "备注", "创建时间", "创建人",
    ]
    widths = [16, 30, 10, 10, 12, 42, 22, 10, 10, 14, 10, 10, 10, 24,
              14, 14, 20, 24, 28, 30, 16, 14, 10, 14, 14, 16, 12, 20, 20, 36, 20, 14]
    _style_header(ws, headers, widths)
    for r_idx, row in enumerate(rows, start=2):
        profile = row["profile_json"] if "profile_json" in row.keys() else "{}"
        try:
            profile = json.loads(profile or "{}")
        except Exception:
            profile = {}
        fields = PROFILE_FIELDS.get(row["customer_type"], [])
        parts = []
        for field_def in fields:
            value = profile.get(field_def["key"])
            if not value:
                continue
            if isinstance(value, list):
                value = "、".join(str(v) for v in value)
            parts.append(f"{field_def['label']}：{value}")
        # 自定义描述项跟在核心字段后面，导出后一眼能看全
        for item in profile.get(PROFILE_CUSTOM_KEY) or []:
            if isinstance(item, dict) and item.get("label") and item.get("value"):
                parts.append(f"{item['label']}：{item['value']}")
        profile_text = "；".join(parts)
        values = [
            row["code"], row["company_name"], row["customer_type"],
            row["cooperation_status"], row["coop_health"] or "", profile_text,
            row["carriers"], row["monthly_volume"], row["volume_unit"], row["monthly_gp"],
            row["incoterms"], row["payment_term"], row["credit_days"], row["value_services"],
            row["contact_name"], row["position"], row["phone"], row["wechat"], row["email"],
            row["website"], row["city"], row["source"], row["level"],
            row["original_developer_name"] or "", row["owner_name"] or "", row["team_name"] or "",
            row["stage"], row["last_follow_at"] or "", row["next_follow_at"] or "", row["remark"],
            row["created_at"], row["creator_name"] or "",
        ]
        for c_idx, value in enumerate(values, start=1):
            cell = ws.cell(row=r_idx, column=c_idx, value=value)
            cell.alignment = Alignment(vertical="top", wrap_text=c_idx in (2, 6, 14, 18, 19, 20, 30))
            cell.border = BORDER
    info = wb.create_sheet("导出说明")
    info.column_dimensions["A"].width = 18
    info.column_dimensions["B"].width = 70
    info["A1"] = "客户数据导出"
    info["A1"].font = TITLE_FONT
    info["A2"], info["B2"] = "导出人", f"{ctx.user.name}（{ctx.user.user['username']}）"
    info["A3"], info["B3"] = "导出时间", now().strftime("%Y-%m-%d %H:%M:%S")
    info["A4"], info["B4"] = "导出条数", str(len(rows))
    info["A5"], info["B5"] = "数据范围", "仅包含当前账号权限范围内的客户，并应用当前列表的搜索与筛选条件"
    info["A6"], info["B6"] = "统计口径", "共导出 " + str(len(rows)) + " 个客户；月均货量按客户填写的单位分别汇总，不做跨单位折算；月均毛利统一按 USD 记录"
    info["A7"], info["B7"] = "客户字段", "客户性质（直客/同行）/ 合作状态（未合作/已合作）/ 开发阶段 / 客户画像 / 合作船司 / 月均货量 / 月均毛利 / 贸易条款 / 付款方式 / 账期 / 增值服务"
    info["A8"], info["B8"] = "客户画像", "直客画像为主做平台、主营产品、主要出口国家、出货量、出货频率、决策人描述、现合作货代、主要特点；同行画像为主做线路、货物类型、合作模式、月出货量、决策人描述、合作货代、合作风险点；另可加自定义描述项。导出时按客户性质合并为一列。"
    audit(ctx.conn, ctx.user.id, "export_customers", "customer", None,
          {"count": len(rows), "filters": {k: v for k, v in ctx.query.items() if k in (
              "search", "customer_type", "level", "stage", "cooperation_status", "payment_term",
              "source", "owner_id", "team_id", "follow", "has_credit", "sort", "order")}}, ctx.ip)
    filename = f"国际物流CRM客户_{now().strftime('%Y%m%d_%H%M')}.xlsx"
    return _xlsx_response(wb, filename)
