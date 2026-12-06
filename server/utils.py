"""Small validation / formatting helpers shared by API handlers."""
from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta
from typing import Any, Iterable

from .config import (
    CARRIERS,
    CONTAINER_TYPES,
    COOP_HEALTH,
    COOPERATION_STATUSES,
    CURRENCIES,
    CUSTOMER_LEVELS,
    CUSTOMER_TYPES,
    DEFAULT_STAGE_BY_STATUS,
    FOLLOW_METHODS,
    FOLLOWUP_KINDS,
    INCOTERMS,
    LANES,
    PAYMENT_TERMS,
    PROFILE_CUSTOM_KEY,
    PROFILE_CUSTOM_LABEL_MAX,
    PROFILE_CUSTOM_LIMIT,
    PROFILE_CUSTOM_VALUE_MAX,
    PROFILE_FIELDS,
    QUOTE_STATUSES,
    ROLES,
    SERVICE_MODES,
    SHIPMENT_STATUSES,
    STAGE_GROUP,
    STAGES,
    TASK_STATUSES,
    VALUE_SERVICES,
    VOLUME_UNITS,
    now,
)


class ApiError(Exception):
    def __init__(self, message: str, status: int = 400, code: str = "bad_request", details=None):
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code
        self.details = details


def require(condition, message: str, status: int = 400):
    if not condition:
        raise ApiError(message, status)


def text(value, field: str, *, required: bool = False, max_len: int = 200) -> str:
    value = "" if value is None else str(value).strip()
    if required and not value:
        raise ApiError(f"{field}不能为空")
    if len(value) > max_len:
        raise ApiError(f"{field}不能超过 {max_len} 个字符")
    return value


def one_of(value, allowed: Iterable[str], field: str, default: str | None = None) -> str:
    allowed = list(allowed)
    value = "" if value is None else str(value).strip()
    if not value:
        if default is not None:
            return default
        raise ApiError(f"请选择{field}")
    if value not in allowed:
        raise ApiError(f"{field}只能是：{'、'.join(allowed)}")
    return value


def parse_dt(value, field: str = "时间", *, required: bool = False, date_only_time: str = "09:00:00"):
    """Parse HTML datetime-local / Excel / common Chinese date strings."""
    if value is None or (isinstance(value, str) and not value.strip()):
        if required:
            raise ApiError(f"{field}不能为空")
        return None
    if isinstance(value, datetime):
        return value.replace(microsecond=0, tzinfo=None)
    if isinstance(value, date):
        return datetime.combine(value, datetime.strptime(date_only_time, "%H:%M:%S").time())
    if isinstance(value, (int, float)):
        # Excel serial date (1900 date system)
        try:
            base = datetime(1899, 12, 30)
            return base + timedelta(days=float(value))
        except Exception:
            raise ApiError(f"{field}格式不正确")
    s = str(value).strip()
    if not s:
        if required:
            raise ApiError(f"{field}不能为空")
        return None
    s = s.replace("年", "-").replace("月", "-").replace("日", "").replace("/", "-")
    s = s.replace("T", " ")
    if re.fullmatch(r"\d{4}-\d{1,2}-\d{1,2}", s):
        y, m, d = [int(x) for x in s.split("-")]
        return datetime(y, m, d, *map(int, date_only_time.split(":")))
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    raise ApiError(f"{field}格式不正确，请使用 YYYY-MM-DD HH:MM")


def parse_date_range(query) -> tuple[str | None, str | None]:
    start = parse_dt(query.get("from"), "开始日期", date_only_time="00:00:00")
    end = parse_dt(query.get("to"), "结束日期", date_only_time="23:59:59")
    if start and end and start > end:
        raise ApiError("开始日期不能晚于结束日期")
    return (
        start.strftime("%Y-%m-%d %H:%M:%S") if start else None,
        end.strftime("%Y-%m-%d %H:%M:%S") if end else None,
    )


def iso_now() -> str:
    return now().strftime("%Y-%m-%d %H:%M:%S")


def json_dumps(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def json_loads(value, default=None):
    if not value:
        return default
    try:
        return json.loads(value)
    except Exception:
        return default


def normalize_company(name: str) -> str:
    """Normalize a company name for duplicate detection.

    Keeps letters/numbers/CJK, lower-cases Latin letters and drops generic
    punctuation/spaces.  This catches differences such as "ABC Logistics" vs
    "ABC LOGISTICS  " or full-width punctuation.
    """
    name = (name or "").lower()
    name = name.translate(str.maketrans("（）［］【】", "()[][]"))
    return re.sub(r"[\s\-_.,，。·&'\"()\[\]/\\]+", "", name)


def normalize_phone(phone: str) -> str:
    return re.sub(r"\D+", "", phone or "")


EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def valid_email(email: str) -> bool:
    return bool(EMAIL_RE.match(email or ""))


def int_arg(value, default: int, *, minimum: int = 1, maximum: int = 100) -> int:
    try:
        n = int(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, n))


def bool_arg(value, default=False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).lower() in ("1", "true", "yes", "on")


def validate_page(page, page_size) -> tuple[int, int]:
    return int_arg(page, 1, maximum=1_000_000), int_arg(page_size, 20, maximum=100)


def check_enum(value, allowed, field):
    return one_of(value, allowed, field)


def customer_type(value):
    return one_of(value, CUSTOMER_TYPES, "客户性质")


def customer_level(value):
    return one_of(value, CUSTOMER_LEVELS, "客户等级", "普通")


def stage(value):
    return one_of(value, STAGES, "开发阶段", "待联系")


def cooperation_status(value):
    return one_of(value, COOPERATION_STATUSES, "合作状态", "未合作")


def coop_health(value):
    """合作健康度只对已合作客户有意义，未合作客户留空。"""
    return one_of(value, COOP_HEALTH, "合作健康度", "")


def followup_kind(value):
    """记录类型：未合作客户记开发过程，已合作客户记合作情况。"""
    return one_of(value, FOLLOWUP_KINDS, "记录类型", "开发")


def stage_in_status(status: str, stage_value: str) -> str:
    """阶段必须落在合作状态对应的分组内，否则给出明确的可选值。

    前端会按合作状态过滤阶段下拉，这里兜住 Excel 导入与直接调接口的情况，
    避免出现「未合作客户停在稳定合作阶段」这种自相矛盾的数据。
    """
    if STAGE_GROUP.get(stage_value) == status:
        return stage_value
    allowed = [s for s, group in STAGE_GROUP.items() if group == status]
    raise ApiError(f"「{status}」客户的阶段只能是：{'、'.join(allowed)}")


def coerce_stage(status: str, stage_value: str) -> str:
    """宽松版：阶段与状态不匹配时回落到该状态的默认阶段（用于 Excel 导入）。"""
    if STAGE_GROUP.get(stage_value) == status:
        return stage_value
    return DEFAULT_STAGE_BY_STATUS[status]


def profile_custom_fields(value, reserved: Iterable[str] = ()) -> list[dict]:
    """校验「自定义描述点」：一批 标签 + 内容 的自由字段。

    - 只接收 ``[{"label": ..., "value": ...}]``（也接受单个 dict 或 JSON 字符串）；
    - 标签与内容都必须非空，空行直接丢弃（前端允许留空行）；
    - 标签去重（同名只保留第一条），且不允许占用核心字段的标签；
    - 最多 ``PROFILE_CUSTOM_LIMIT`` 条，超出的部分报错而不是静默丢弃。
    """
    if not value:
        return []
    if isinstance(value, str):
        data = json_loads(value, [])
    else:
        data = value
    if isinstance(data, dict):
        data = [data]
    if not isinstance(data, list):
        raise ApiError("自定义描述格式不正确")
    reserved_set = {str(r).strip() for r in reserved if str(r).strip()}
    picked: list[dict] = []
    seen: set[str] = set()
    for item in data:
        if not isinstance(item, dict):
            continue
        label = str(item.get("label") or "").strip()
        content = str(item.get("value") or "").strip()
        if not label and not content:
            continue
        if not label:
            raise ApiError("自定义描述需要填写描述项名称")
        if len(label) > PROFILE_CUSTOM_LABEL_MAX:
            raise ApiError(f"自定义描述项名称不能超过 {PROFILE_CUSTOM_LABEL_MAX} 个字")
        if not content:
            raise ApiError(f"自定义描述「{label}」的内容不能为空")
        if len(content) > PROFILE_CUSTOM_VALUE_MAX:
            raise ApiError(f"自定义描述「{label}」的内容不能超过 {PROFILE_CUSTOM_VALUE_MAX} 个字")
        if label in reserved_set:
            raise ApiError(f"「{label}」是画像内置字段，请直接在对应字段里填写")
        if label in seen:
            continue
        seen.add(label)
        picked.append({"label": label, "value": content})
    if len(picked) > PROFILE_CUSTOM_LIMIT:
        raise ApiError(f"自定义描述最多添加 {PROFILE_CUSTOM_LIMIT} 项")
    return picked


def customer_profile(value, ctype: str) -> dict:
    """按客户性质校验画像字段，并保留用户自定义的描述点。

    直客看“货”（平台、产品、出口国家、出货量、频率、决策人、现用货代、特点），
    同行看“线路”（主做线路、货物类型、合作模式、月出货量、决策人、合作货代、风险点）。
    只保留该性质对应的键，切换性质后旧字段自然被丢弃，不会串到另一种画像里。
    自定义描述统一放在 ``custom`` 键下，任何性质都可用。
    """
    fields = PROFILE_FIELDS.get(ctype) or []
    if not value:
        return {}
    if isinstance(value, str):
        data = json_loads(value, {})
    elif isinstance(value, dict):
        data = value
    else:
        raise ApiError("客户画像格式不正确")
    if not isinstance(data, dict):
        raise ApiError("客户画像格式不正确")
    result = {}
    for field in fields:
        raw = data.get(field["key"])
        if raw is None or raw == "" or raw == []:
            continue
        label = field["label"]
        if field["type"] == "multi":
            picked = multi_values(raw, field["options"], label, max_items=6)
            if picked:
                result[field["key"]] = picked
        elif field["type"] == "select":
            picked = one_of(raw, field["options"], label, "")
            if picked:
                result[field["key"]] = picked
        else:
            picked = text(raw, label, max_len=300)
            if picked:
                result[field["key"]] = picked
    custom = profile_custom_fields(data.get(PROFILE_CUSTOM_KEY), [f["label"] for f in fields])
    if custom:
        result[PROFILE_CUSTOM_KEY] = custom
    return result


def task_status(value):
    return one_of(value, TASK_STATUSES, "任务状态")


def follow_method(value):
    return one_of(value, FOLLOW_METHODS, "跟进方式")


def coop_health_label(value):
    return one_of(value, COOP_HEALTH, "合作健康度", "")


def lane(value):
    """航线：允许留空（新客户尚未确认），但填了就必须是受支持的值。"""
    return one_of(value, LANES, "主营航线", "")


def service_mode(value):
    return one_of(value, SERVICE_MODES, "服务方式", "")


def incoterms(value):
    return one_of(value, INCOTERMS, "贸易条款", "")


def payment_term(value):
    return one_of(value, PAYMENT_TERMS, "付款方式", "")


def volume_unit(value):
    return one_of(value, VOLUME_UNITS, "货量单位", "TEU")


def currency(value):
    return one_of(value, CURRENCIES, "币种", "USD")


def quote_status(value):
    return one_of(value, QUOTE_STATUSES, "报价状态", "待回复")


def shipment_status(value):
    return one_of(value, SHIPMENT_STATUSES, "出货状态", "已订舱")


def multi_values(value, allowed, field: str, *, max_items: int = 12) -> str:
    """校验并归一化多选字段（箱型、船司、增值服务），返回逗号分隔字符串。

    接受数组或中英文逗号分隔的字符串，忽略空值与重复项，未知取值直接报错，
    避免脏数据进入统计口径。
    """
    if value is None or value == "":
        return ""
    if isinstance(value, (list, tuple, set)):
        items = [str(v).strip() for v in value]
    else:
        raw = str(value).replace("，", ",").replace(";", ",").replace("；", ",")
        items = [v.strip() for v in raw.split(",")]
    picked = []
    for item in items:
        if not item:
            continue
        if item not in allowed:
            raise ApiError(f"{field}只能是：{'、'.join(allowed)}")
        if item not in picked:
            picked.append(item)
    if len(picked) > max_items:
        raise ApiError(f"{field}最多选择 {max_items} 项")
    return ",".join(picked)


def container_types(value):
    return multi_values(value, CONTAINER_TYPES, "常用箱型")


def carriers(value):
    return multi_values(value, CARRIERS, "常用船司")


def carrier(value):
    """单条报价/出货记录只对应一家船司。"""
    return one_of(value, CARRIERS, "船司", "")


def value_services(value):
    return multi_values(value, VALUE_SERVICES, "增值服务")


def number(value, field: str, *, default: float = 0.0, minimum: float = 0.0, maximum: float = 10**9) -> float:
    if value is None or (isinstance(value, str) and not value.strip()):
        return default
    if isinstance(value, str):
        value = value.replace(",", "").replace("，", "").strip()
    try:
        n = float(value)
    except (TypeError, ValueError):
        raise ApiError(f"{field}必须是数字")
    if n < minimum:
        raise ApiError(f"{field}不能小于 {minimum:g}")
    if n > maximum:
        raise ApiError(f"{field}数值过大")
    return round(n, 2)


def split_multi(value) -> list[str]:
    if not value:
        return []
    return [v for v in str(value).replace("，", ",").split(",") if v]


def role(value):
    return one_of(value, ROLES, "角色")


def safe_like(value: str) -> str:
    return "%" + (value or "").replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def today_bounds() -> tuple[str, str]:
    n = now()
    start = n.strftime("%Y-%m-%d 00:00:00")
    end = n.strftime("%Y-%m-%d 23:59:59")
    return start, end
