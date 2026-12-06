"""Global configuration and time helpers.

The app intentionally keeps configuration in the backend.  Nothing secret is
ever sent to the browser; the SQLite path and session secret live here only.
"""
from __future__ import annotations

import os
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("CRM_DATA_DIR", BASE_DIR / "data")).resolve()
DB_PATH = Path(os.environ.get("CRM_DB_PATH", DATA_DIR / "crm.db")).resolve()
STATIC_DIR = BASE_DIR / "static"

# 托管平台（云托管 / 站点沙箱）通过 PORT 注入监听端口：此时必须绑定 0.0.0.0，
# 否则反向代理连不进来。本地直接运行时仍只监听 127.0.0.1，避免暴露到局域网。
HOST = os.environ.get("CRM_HOST") or ("0.0.0.0" if os.environ.get("PORT") else "127.0.0.1")
# CRM_PORT 显式优先，平台注入的 PORT 兜底。
PORT = int(os.environ.get("CRM_PORT") or os.environ.get("PORT") or "8000")
SESSION_COOKIE = "crm_session"
SESSION_TTL_DAYS = int(os.environ.get("CRM_SESSION_DAYS", "7"))
SECURE_COOKIE = os.environ.get("CRM_SECURE_COOKIE", "0").lower() in ("1", "true", "yes")
MAX_JSON_BODY = int(os.environ.get("CRM_MAX_BODY", str(18 * 1024 * 1024)))
APP_NAME = "国际物流CRM"
APP_VERSION = "3.2.0"
# 首次启动时创建的管理员账号。生产环境请通过 CRM_ADMIN_PASSWORD 显式指定。
# 未指定时按 CRM_SEED_DEMO 区分：
#   演示库（SEED_DEMO=1）用固定的演示口令，方便直接登录试用；
#   生产库（SEED_DEMO=0）随机生成一次性口令，只在启动日志里打印一次。
# 仓库里刻意不写任何默认口令，避免公开代码即等于公开登录密码。
ADMIN_USERNAME = os.environ.get("CRM_ADMIN_USERNAME", "admin")
_SEED_DEMO_ENV = os.environ.get("CRM_SEED_DEMO", "1").lower() not in ("0", "false", "no")
# Set CRM_SEED_DEMO=0 for a clean production database (only the administrator).
SEED_DEMO = _SEED_DEMO_ENV
DEMO_ADMIN_PASSWORD = "Admin@123"
# 演示库里的业务账户共用这个口令（仅 SEED_DEMO=1 时写入数据库）。
DEMO_STAFF_PASSWORD = os.environ.get("CRM_DEMO_STAFF_PASSWORD", "Staff@123")
ADMIN_PASSWORD_IS_GENERATED = not os.environ.get("CRM_ADMIN_PASSWORD")
ADMIN_PASSWORD = os.environ.get("CRM_ADMIN_PASSWORD") or (
    DEMO_ADMIN_PASSWORD if SEED_DEMO else secrets.token_urlsafe(12)
)
ADMIN_NAME = os.environ.get("CRM_ADMIN_NAME", "系统管理员")

# The business always works in China Standard Time.  Using a fixed offset keeps
# date bucketing deterministic on servers configured for UTC or another zone.
CST = timezone(timedelta(hours=8))

# 客户性质只有两类：直客（BCO 货主，自己出货）与同行（货代 / NVOCC / 代理
# / 报关拖车仓储等同行服务商）。性质决定客户画像的字段与话术，是第一分类维度。
CUSTOMER_TYPES = ["直客", "同行"]
TYPE_COLORS = {"直客": "#2563eb", "同行": "#7c3aed"}
TYPE_HINTS = {
    "直客": "自己出货的货主：跨境电商、外贸公司、工厂、品牌方",
    "同行": "同行业者：货代、NVOCC、海外代理、报关行、拖车行、仓储",
}
# 画像分组说明（详情页 / 表单副标题）
PROFILE_HINTS = {
    "直客": "直客看“货”：卖什么、在哪个平台卖、卖到哪些国家、出多少货",
    "同行": "同行看“线路与资源”：主做线路、货物类型、合作模式与风险点",
}
CUSTOMER_LEVELS = ["普通", "重点"]

# 合作状态：客户是否已经真正下单走货。它不是阶段，而是阶段的“大前提”：
# 未合作客户跟的是开发过程，已合作客户跟的是合作情况（月度货量、异常、续约）。
COOPERATION_STATUSES = ["未合作", "已合作"]
COOPERATION_COLORS = {"未合作": "#0ea5e9", "已合作": "#10b981"}

# 未合作（开发阶段）：从线索到首单之前的推进路径。
DEV_STAGES = ["待联系", "已联系", "需求确认", "已报价", "暂缓开发", "已流失"]
# 已合作（合作阶段）：首单之后的关系维护路径，试单是合作的第一阶段。
COOP_STAGES = ["试单中", "稳定合作", "暂停合作", "已终止"]
STAGES = DEV_STAGES + COOP_STAGES
STAGE_GROUP = {name: "未合作" for name in DEV_STAGES} | {name: "已合作" for name in COOP_STAGES}
STAGE_COLORS = {
    "待联系": "#64748b",
    "已联系": "#0ea5e9",
    "需求确认": "#6366f1",
    "已报价": "#8b5cf6",
    "暂缓开发": "#94a3b8",
    "已流失": "#ef4444",
    "试单中": "#f59e0b",
    "稳定合作": "#10b981",
    "暂停合作": "#f97316",
    "已终止": "#64748b",
}
# 每个合作状态的默认阶段：切换状态时若原阶段不属于目标分组，自动落到默认阶段。
DEFAULT_STAGE_BY_STATUS = {"未合作": "待联系", "已合作": "试单中"}
# 不再需要跟进的状态（从待跟进 / 逾期统计中排除）
CLOSED_STAGES = ["已流失", "已终止"]
WON_STAGE = "稳定合作"
# 历史阶段 → 新阶段。四代模型叠加，保留历史语义。
STAGE_MIGRATION = {
    "待联系": "待联系",
    "已联系": "已联系",
    "有意向": "需求确认",
    "需求确认": "需求确认",
    "跟进中": "已报价",
    "已报价": "已报价",
    "已成交": "稳定合作",
    "试单中": "试单中",
    "稳定合作": "稳定合作",
    "暂缓跟进": "暂缓开发",
    "暂停合作": "暂停合作",
    "已流失": "已流失",
    "已终止": "已终止",
}
# 旧客户性质 → 两类。原来单列的报关行 / 拖车行 / 仓储 / 海外代理本质上都是
# 同行业者，迁移时统一并入「同行」。
TYPE_MIGRATION = {
    "直客": "直客",
    "同行": "同行",
    "海外代理": "同行",
    "报关行": "同行",
    "拖车行": "同行",
    "仓储": "同行",
}

# 已合作客户的合作健康度：销售每周扫一遍，提前发现要掉量的客户。
COOP_HEALTH = ["良好", "正常", "预警", "流失风险"]
COOP_HEALTH_COLORS = {"良好": "#10b981", "正常": "#0ea5e9", "预警": "#f59e0b", "流失风险": "#ef4444"}

# 客户画像：直客看“货”（卖什么、在哪卖、卖到哪、量多大），同行看“线路与资源”。
DIRECT_SHIP_FREQ = ["每周", "每两周", "每月", "每季度", "不定期"]
DIRECT_PLATFORMS = ["亚马逊", "TEMU", "独立站", "TikTok Shop", "eBay", "沃尔玛", "其他"]

PEER_COOP_MODELS = ["订舱代理", "代操作", "拼箱集货", "目的港代理", "其他"]

# 画像字段定义（键 → 标签 + 控件类型），前端按客户性质渲染不同分组。
# type: text / textarea / select / multi；select 的 options 由接口下发，前端不自带取值。
PROFILE_FIELDS = {
    "直客": [
        {"key": "platform", "label": "主做平台", "type": "text",
         "placeholder": "亚马逊 / TEMU / 独立站 / TikTok Shop，多个用顿号分隔"},
        {"key": "product", "label": "主营产品", "type": "text",
         "placeholder": "如：户外家具、汽配、消费电子、家居百货"},
        {"key": "export_countries", "label": "主要出口国家", "type": "text",
         "placeholder": "如：美国、加拿大、墨西哥"},
        {"key": "shipment_volume", "label": "出货量", "type": "text",
         "placeholder": "如：15 TEU/月、200 CBM/月、每周 1 柜"},
        {"key": "ship_freq", "label": "出货频率", "type": "select", "options": DIRECT_SHIP_FREQ},
        {"key": "decision_desc", "label": "决策人描述", "type": "textarea",
         "placeholder": "对接人角色、话语权、决策风格，如：老板拍价，物流经理执行，砍价狠"},
        {"key": "current_forwarder", "label": "现合作货代", "type": "text",
         "placeholder": "现在把货交给谁、几家在用"},
        {"key": "feature", "label": "主要特点", "type": "textarea",
         "placeholder": "如：旺季出货集中、要时效、看重账期、爱比价"},
    ],
    "同行": [
        {"key": "main_routes", "label": "主做线路", "type": "text",
         "placeholder": "如：美西整柜、美东拼箱、加拿大内陆"},
        {"key": "cargo_types", "label": "货物类型", "type": "text",
         "placeholder": "如：家具、普货、带电产品、服装鞋帽"},
        {"key": "coop_model", "label": "合作模式", "type": "select", "options": PEER_COOP_MODELS},
        {"key": "monthly_volume", "label": "月出货量", "type": "text",
         "placeholder": "如：80 TEU/月、500 CBM/月"},
        {"key": "decision_desc", "label": "决策人描述", "type": "textarea",
         "placeholder": "对接人角色与决策链，如：操作主管对接、老板定价格"},
        {"key": "coop_forwarder", "label": "合作货代", "type": "text",
         "placeholder": "目前合作/走货的船司或上游货代"},
        {"key": "risk", "label": "合作风险点", "type": "textarea",
         "placeholder": "账期拖延、报价不稳、货损投诉、只做目的港…"},
    ],
}

# 自定义描述点：核心字段覆盖不到的信息，用户可自行添加（label + value）
PROFILE_CUSTOM_KEY = "custom"
PROFILE_CUSTOM_LIMIT = 20
PROFILE_CUSTOM_LABEL_MAX = 20
PROFILE_CUSTOM_VALUE_MAX = 300

# 旧版画像键 → 自定义描述项标签（升级时把旧字段转成自定义项，信息不丢）
PROFILE_LEGACY_LABELS = {
    "industry": "所属行业",
    "cargo_value": "单票货值",
    "decision_role": "决策人角色",
    "pain_point": "主要痛点",
    "peer_role": "同行角色",
    "rebate": "返点比例",
    "resources": "核心资源",
    "strength": "优势线路 / 资源",
    "ship_freq": "出货频率",
    "current_forwarder": "现合作货代",
    "product": "主营产品",
    "coop_model": "合作模式",
    "risk": "合作风险点",
}

# 美线主要航线方向（仅用于报价 / 出货单票，客户档案不再维护主营航线）
LANES = ["美西", "美东", "美中", "加拿大", "墨西哥", "其他"]
# 货代服务方式（仅用于报价 / 出货单票）
SERVICE_MODES = ["整柜 FCL", "拼箱 LCL", "空运 AIR", "快递小包", "海外仓", "目的港代理"]
CONTAINER_TYPES = ["20GP", "40GP", "40HQ", "45HQ", "20RF", "40RF", "45RF", "散货 CBM"]
CARRIERS = ["MATSON", "CMA CGM", "COSCO", "OOCL", "ONE", "EVERGREEN", "HAPAG-LLOYD", "ZIM", "MSC", "MAERSK", "其他"]
INCOTERMS = ["FOB", "EXW", "CIF", "DDP", "DDU", "FCA", "CFR"]
PAYMENT_TERMS = ["预付", "到付", "票结", "周结", "月结"]
VOLUME_UNITS = ["TEU", "柜", "票", "CBM", "KG"]
# 货代增值服务：报关、拖车、仓储、保险、目的港清关、派送、贴标换标
VALUE_SERVICES = ["报关", "拖车", "仓储", "保险", "目的港清关", "派送", "贴标换标"]
CURRENCIES = ["USD", "RMB"]
QUOTE_STATUSES = ["待回复", "已接受", "已拒绝", "已过期"]
SHIPMENT_STATUSES = ["已订舱", "已放舱", "已开船", "已到港", "已签收", "已取消"]
# 常用起运港 / 目的港建议（前端 datalist，可自由填写）
POL_OPTIONS = ["深圳盐田", "深圳蛇口", "广州南沙", "上海", "宁波", "青岛", "天津", "厦门", "香港"]
POD_OPTIONS = [
    "洛杉矶", "长滩", "纽约", "萨凡纳", "休斯顿", "芝加哥", "达拉斯",
    "西雅图", "奥克兰", "迈阿密", "温哥华", "多伦多", "墨西哥城",
]
# 跟进 / 开发动作方式：开发阶段多用电话、陌拜，合作阶段多用微信、邮件、拜访
FOLLOW_METHODS = ["电话", "微信", "邮件", "陌拜", "拜访", "展会", "面谈", "其他"]
# 记录类型：未合作客户记“开发过程”，已合作客户记“合作情况”
FOLLOWUP_KINDS = ["开发", "合作"]
# 开发结果（前端快捷选项，仍允许自由填写）
DEV_RESULTS = ["未接通", "已接通待跟进", "需求确认中", "已报价待回复", "需决策人拍板", "客户拒绝", "暂无进展", "已转合作"]
# 合作情况（已合作客户的跟进结果）
COOP_RESULTS = ["正常出货", "货量提升", "货量下滑", "出现异常", "暂停走货", "已恢复"]
TASK_STATUSES = ["待处理", "已完成", "已取消"]
# 系统只保留两类账号：管理员账户与业务账户。
ROLES = ["admin", "staff"]
ROLE_LABELS = {"admin": "管理员", "staff": "业务账户"}

# 业务账户可在“本人负责的客户”范围内执行的操作。
# 管理员始终拥有全部权限，不受此表限制；配置项只影响业务账户。
BUSINESS_PERMISSIONS = [
    {
        "key": "customer_create",
        "label": "新增客户",
        "description": "允许新建客户档案，客户自动归属本人",
        "default": True,
    },
    {
        "key": "customer_edit",
        "label": "编辑客户",
        "description": "允许修改本人负责客户的资料与开发阶段",
        "default": True,
    },
    {
        "key": "customer_delete",
        "label": "删除客户",
        "description": "允许将本人负责客户移入回收站（仅管理员可恢复）",
        "default": False,
    },
    {
        "key": "customer_followup",
        "label": "新增跟进",
        "description": "允许为本人负责客户添加跟进记录",
        "default": True,
    },
    {
        "key": "customer_import",
        "label": "Excel 导入",
        "description": "允许通过 Excel 批量导入客户（只能导入到本人名下）",
        "default": True,
    },
    {
        "key": "customer_export",
        "label": "Excel 导出",
        "description": "允许导出本人负责的客户数据",
        "default": True,
    },
    {
        "key": "task_manage",
        "label": "任务管理",
        "description": "允许创建、编辑、完成与删除本人任务",
        "default": True,
    },
    {
        "key": "report_view",
        "label": "查看个人报表",
        "description": "允许查看本人客户开发与跟进的统计报表",
        "default": True,
    },
]
BUSINESS_PERMISSION_KEYS = [item["key"] for item in BUSINESS_PERMISSIONS]
DEFAULT_BUSINESS_PERMISSIONS = {item["key"]: item["default"] for item in BUSINESS_PERMISSIONS}
# 管理员专属能力，不对外开放配置。
ADMIN_ONLY_CAPABILITIES = [
    "查看与操作全部客户（含其他业务账户名下客户）",
    "客户转交、离职账户客户回收",
    "删除客户并从回收站恢复",
    "业务账户的新增 / 编辑 / 停用 / 删除",
    "重置或修改业务账户密码",
    "配置业务账户权限项",
    "团队、客户来源、操作日志、导入记录管理",
]
CLOSED_STAGES = ["已流失", "已终止"]
DEFAULT_SOURCES = [
    "电话开发",
    "线下陌拜",
    "阿里巴巴国际站",
    "展会",
    "老客户介绍",
    "官网询盘",
    "领英",
    "Freightos 询价",
    "海外代理推荐",
    "其他",
]


def now() -> datetime:
    """Current China Standard Time as a naive datetime (stored in SQLite)."""
    return datetime.now(CST).replace(tzinfo=None, microsecond=0)


def today() -> str:
    return now().strftime("%Y-%m-%d")


def fmt_dt(value) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    return str(value)


def dt_str(value: datetime | None = None) -> str:
    return fmt_dt(value or now())


def day_start(offset: int = 0) -> datetime:
    d = now().date() + timedelta(days=offset)
    return datetime(d.year, d.month, d.day)


def days_ago(days: int, hour: int = 10, minute: int = 30) -> datetime:
    base = now() - timedelta(days=days)
    return datetime(base.year, base.month, base.day, hour, minute)


def month_start(dt: datetime | None = None) -> datetime:
    dt = dt or now()
    return datetime(dt.year, dt.month, 1)


def add_months(dt: datetime, months: int) -> datetime:
    month = dt.month - 1 + months
    year = dt.year + month // 12
    month = month % 12 + 1
    day = min(dt.day, [31, 29 if year % 4 == 0 and (year % 100 != 0 or year % 400 == 0) else 28,
                       31, 30, 31, 30, 31, 31, 30, 31, 30, 31][month - 1])
    return datetime(year, month, day)
