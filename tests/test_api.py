#!/usr/bin/env python3
"""国际物流CRM 后端接口验收测试（Python 3 unittest，无第三方测试库）。

设计原则
--------
* 每个测试进程使用独立的临时数据目录（``CRM_DB_PATH`` / ``CRM_DATA_DIR``）
  与随机空闲端口，通过 subprocess 启动 ``app.py``，绝不接触 ``data/crm.db``
  与 8000 端口的现有服务。
* 只通过真实 HTTP 接口（urllib + CookieJar）验证行为，不 import 后端代码。
* 测试按 ``test_01`` … ``test_16`` 的字母顺序执行，部分用例依赖前序用例
  产生的数据（新建客户/跟进/任务等），退出时统一终止子进程并清理临时目录。
* Excel 用例需要 openpyxl：测试脚本会自动切换到带有 openpyxl 的 Python
  （默认优先 /Users/evanyu/.dsh/dsh-runtimes/dsh-primary-runtime/dependencies/python/bin/python3）。

运行方式（在仓库根目录）::

    python3 tests/test_api.py -v

或：

    CRM_QA_PYTHON=/path/to/python3 tests/test_api.py -v
"""
from __future__ import annotations

import base64
import datetime
import http.cookiejar
import io
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

try:  # openpyxl 用于 Excel 接口验收（模板/导出/导入）
    from openpyxl import Workbook, load_workbook

    HAS_OPENPYXL = True
except Exception:  # pragma: no cover - 仅在缺依赖的解释器上触发
    Workbook = load_workbook = None
    HAS_OPENPYXL = False

PYTHON_CANDIDATES = [
    os.environ.get("CRM_QA_PYTHON"),
    "/Users/evanyu/.dsh/dsh-runtimes/dsh-primary-runtime/dependencies/python/bin/python3",
    sys.executable,
    shutil.which("python3"),
    "/usr/bin/python3",
]


def _python_has_openpyxl(path: str) -> bool:
    if not path or not os.path.exists(path):
        return False
    try:
        proc = subprocess.run(
            [path, "-c", "import openpyxl"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=30,
        )
        return proc.returncode == 0
    except Exception:
        return False


def find_python_with_openpyxl() -> str | None:
    seen = set()
    for candidate in PYTHON_CANDIDATES:
        if not candidate:
            continue
        real = os.path.realpath(candidate)
        if real in seen:
            continue
        seen.add(real)
        if _python_has_openpyxl(candidate):
            return candidate
    return None


if not HAS_OPENPYXL:
    # 当前解释器缺 openpyxl 时自动切换到满足依赖的解释器重新执行本文件。
    _target = find_python_with_openpyxl()
    if _target and os.path.realpath(_target) != os.path.realpath(sys.executable):
        os.execv(_target, [_target, os.path.abspath(__file__)] + sys.argv[1:])
    sys.stderr.write(
        "错误：需要 openpyxl 才能运行 Excel 验收用例，请使用带 openpyxl 的 Python 运行，"
        "例如 /Users/evanyu/.dsh/dsh-runtimes/dsh-primary-runtime/dependencies/python/bin/python3\n"
    )
    raise SystemExit(2)

SERVER_PYTHON = find_python_with_openpyxl() or sys.executable

# 测试自己指定管理员口令，不依赖代码里硬编码的默认值。
TEST_ADMIN_PASSWORD = "Test@" + secrets.token_hex(6)
TEST_STAFF_PASSWORD = "Test@" + secrets.token_hex(6)

SEED_ACCOUNTS = {
    "admin": TEST_ADMIN_PASSWORD,
    "sales1": "Staff@123",
    "sales2": "Staff@123",
    "sales3": "Staff@123",
    "sales4": "Staff@123",
    "sales_old": "Staff@123",
}


def fmt(dt: datetime.datetime) -> str:
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def parse_json(raw: bytes | str | None):
    if not raw:
        return {}
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", "replace")
    try:
        return json.loads(raw)
    except Exception:
        return {}


def free_port() -> int:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]
    finally:
        sock.close()


class ApiClient:
    """带 CookieJar 的最小 HTTP 客户端（urllib，无第三方依赖）。"""

    def __init__(self, base_url: str):
        self.base_url = base_url.rstrip("/")
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.jar)
        )

    def request(self, method: str, path: str, body=None, timeout: int = 120):
        data = None
        headers = {}
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(
            self.base_url + path, data=data, headers=headers, method=method.upper()
        )
        try:
            with self.opener.open(req, timeout=timeout) as resp:
                return resp.getcode(), resp.read(), dict(resp.headers)
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read(), dict(exc.headers)

    def json(self, method: str, path: str, body=None, timeout: int = 120):
        status, raw, headers = self.request(method, path, body, timeout=timeout)
        return status, parse_json(raw), headers

    def cookie_names(self):
        return {cookie.name for cookie in self.jar}


class BackendAcceptanceTest(unittest.TestCase):
    maxDiff = 4000

    # ------------------------------------------------------------------ 环境
    @classmethod
    def setUpClass(cls):
        cls.tmpdir = tempfile.mkdtemp(prefix="crm_qa_")
        cls.db_path = os.path.join(cls.tmpdir, "data", "crm.db")
        os.makedirs(os.path.dirname(cls.db_path), exist_ok=True)
        cls.server_log_path = os.path.join(cls.tmpdir, "server.log")
        cls.server = None
        cls.log_handle = None
        cls.clients: dict[str, ApiClient] = {}
        cls.start_server()
        cls.bootstrap()

    @classmethod
    def tearDownClass(cls):
        cls.stop_server()
        shutil.rmtree(cls.tmpdir, ignore_errors=True)

    @classmethod
    def start_server(cls):
        cls.port = free_port()
        cls.base_url = "http://127.0.0.1:%d" % cls.port
        env = dict(os.environ)
        env.update(
            {
                "CRM_DB_PATH": cls.db_path,
                "CRM_DATA_DIR": os.path.dirname(cls.db_path),
                "CRM_HOST": "127.0.0.1",
                "CRM_PORT": str(cls.port),
                "CRM_HTTP_LOG": "0",
                "PYTHONUNBUFFERED": "1",
                # 演示库 + 测试自带的管理员口令，与仓库里的默认值完全解耦。
                "CRM_SEED_DEMO": "1",
                "CRM_ADMIN_PASSWORD": TEST_ADMIN_PASSWORD,
            }
        )
        cls.log_handle = open(cls.server_log_path, "ab")
        cls.server = subprocess.Popen(
            [SERVER_PYTHON, "app.py", "--host", "127.0.0.1", "--port", str(cls.port)],
            cwd=ROOT,
            env=env,
            stdout=cls.log_handle,
            stderr=subprocess.STDOUT,
        )
        deadline = time.time() + 60
        while time.time() < deadline:
            if cls.server.poll() is not None:
                tail = cls._server_log_tail()
                raise RuntimeError("测试服务启动失败:\n%s" % tail)
            try:
                with urllib.request.urlopen(cls.base_url + "/api/health", timeout=2) as resp:
                    if resp.getcode() == 200:
                        return
            except Exception:
                time.sleep(0.15)
        raise RuntimeError("测试服务 60 秒内未就绪:\n%s" % cls._server_log_tail())

    @classmethod
    def _server_log_tail(cls, lines: int = 40) -> str:
        try:
            with open(cls.server_log_path, "r", encoding="utf-8", errors="replace") as fh:
                return "".join(fh.readlines()[-lines:])
        except Exception:
            return "<无日志>"

    @classmethod
    def stop_server(cls):
        if cls.server is not None:
            if cls.server.poll() is None:
                cls.server.terminate()
                try:
                    cls.server.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    cls.server.kill()
                    cls.server.wait(timeout=10)
            cls.server = None
        if cls.log_handle is not None:
            try:
                cls.log_handle.close()
            except Exception:
                pass
            cls.log_handle = None

    @classmethod
    def login(cls, username: str, password: str):
        client = ApiClient(cls.base_url)
        status, data, headers = client.json(
            "POST", "/api/auth/login", {"username": username, "password": password}
        )
        return client, status, data, headers

    @classmethod
    def bootstrap(cls):
        for username in ("admin", "sales1"):
            client, status, data, _ = cls.login(username, SEED_ACCOUNTS[username])
            if status != 200:
                raise RuntimeError("初始化登录失败 %s: %s %s" % (username, status, data))
            cls.clients[username] = client
            # 便于其它账号按需登录
            if username not in SEED_ACCOUNTS:
                raise RuntimeError("未知演示账号")
        status, data, _ = cls.clients["admin"].json("GET", "/api/users")
        if status != 200:
            raise RuntimeError("读取用户失败: %s %s" % (status, data))
        cls.users = {u["username"]: u for u in data["users"]}
        status, data, _ = cls.clients["admin"].json("GET", "/api/teams")
        if status != 200:
            raise RuntimeError("读取团队失败: %s %s" % (status, data))
        cls.teams = data["teams"]
        cls.team1 = next(t for t in cls.teams if "美西" in t["name"])
        cls.team2 = next(t for t in cls.teams if "美东" in t["name"])
        status, data, _ = cls.clients["admin"].json(
            "GET", "/api/customers?page_size=100"
        )
        if status != 200:
            raise RuntimeError("读取客户失败: %s %s" % (status, data))
        cls.seed_customers = data["customers"]
        cls.customer_map = {c["company_name"]: c for c in cls.seed_customers}

    # ------------------------------------------------------------------ 辅助
    def api(self, user: str, method: str, path: str, body=None):
        status, data, _ = self.clients[user].json(method, path, body)
        return status, data

    def get(self, user: str, path: str, params: dict | None = None):
        if params:
            query = urllib.parse.urlencode(
                {k: v for k, v in params.items() if v is not None}
            )
            path = path + ("&" if "?" in path else "?") + query
        return self.api(user, "GET", path)

    def get_binary(self, user: str, path: str, params: dict | None = None):
        if params:
            query = urllib.parse.urlencode(
                {k: v for k, v in params.items() if v is not None}
            )
            path = path + ("&" if "?" in path else "?") + query
        return self.clients[user].request("GET", path)

    def uid(self, username: str) -> int:
        return self.users[username]["id"]

    def customer_id(self, company: str) -> int:
        return self.customer_map[company]["id"]

    def server_now(self) -> datetime.datetime:
        client = ApiClient(self.base_url)
        status, data, _ = client.json("GET", "/api/health")
        self.assertEqual(status, 200, "健康检查失败")
        return datetime.datetime.strptime(data["time"], "%Y-%m-%d %H:%M:%S")

    def server_today(self) -> str:
        return self.server_now().strftime("%Y-%m-%d")

    def admin_list(self, **params):
        params.setdefault("page_size", 100)
        status, data = self.get("admin", "/api/customers", params)
        self.assertEqual(status, 200, "客户列表请求失败: %s" % data)
        return data

    def assert_error(self, status, data, expected_status: int, code: str | None = None, msg: str = ""):
        self.assertEqual(status, expected_status, "%s 期望 %s 实际 %s: %s" % (msg, expected_status, status, data))
        self.assertFalse(data.get("ok", True), "%s 失败响应应包含 ok=false" % msg)
        error = data.get("error") or {}
        self.assertTrue(error.get("message"), "%s 应返回错误信息" % msg)
        if code is not None:
            self.assertEqual(error.get("code"), code, "%s 错误码不符: %s" % (msg, error))

    # ==================================================================
    # 1. 登录与基础鉴权
    # ==================================================================
    def test_01_login_and_auth(self):
        for username, password, role in (
            ("admin", TEST_ADMIN_PASSWORD, "admin"),
            ("sales1", "Staff@123", "staff"),
        ):
            client, status, data, headers = self.login(username, password)
            self.assertEqual(status, 200, "登录失败 %s: %s" % (username, data))
            self.assertTrue(data.get("ok"))
            self.assertEqual(data["user"]["username"], username)
            self.assertEqual(data["user"]["role"], role)
            cookie = headers.get("Set-Cookie", "")
            self.assertIn("crm_session=", cookie, "登录应下发会话 Cookie")
            self.assertIn("HttpOnly", cookie, "会话 Cookie 应为 HttpOnly")
            self.clients[username] = client

        status, data = self.api("admin", "GET", "/api/auth/me")
        self.assertEqual(status, 200)
        self.assertEqual(data["user"]["username"], "admin")

        # 账号类型只有两类：管理员 / 业务账户（旧的 manager/sales 模型已彻底移除）
        status, admin_meta = self.api("admin", "GET", "/api/meta")
        self.assertEqual(status, 200, "读取元数据失败: %s" % admin_meta)
        self.assertEqual(
            {r["value"] for r in admin_meta["roles"]}, {"admin", "staff"}, "系统只应保留管理员与业务账户两类账号"
        )
        self.assertEqual(
            {r["label"] for r in admin_meta["roles"]}, {"管理员", "业务账户"}, "账号类型名称应为管理员/业务账户"
        )
        self.assertTrue(admin_meta["permissions"]["is_admin"])
        self.assertTrue(admin_meta["permissions"]["can_view_all_customers"], "管理员可查看全部客户")
        self.assertTrue(admin_meta["permissions"]["can_manage_accounts"], "管理员可管理业务账户")
        self.assertTrue(admin_meta["permissions"]["can_view_audit_logs"])
        self.assertTrue(admin_meta.get("admin_capabilities"), "管理员应下发专属能力清单")

        status, staff_meta = self.api("sales1", "GET", "/api/meta")
        self.assertEqual(status, 200)
        self.assertTrue(staff_meta["permissions"]["is_staff"])
        self.assertFalse(staff_meta["permissions"]["can_view_all_customers"], "业务账户不可查看全部客户")
        self.assertFalse(staff_meta["permissions"]["can_manage_accounts"], "业务账户不可管理账号")
        self.assertFalse(staff_meta["permissions"]["can_view_audit_logs"], "业务账户不可查看审计日志")
        self.assertFalse(staff_meta["permissions"]["can_transfer"], "业务账户不可转交客户")
        self.assertTrue(staff_meta["permissions"]["permission_items"], "应下发可配置的权限项清单")

        # 错误密码 -> 401
        bad = ApiClient(self.base_url)
        status, data, _ = bad.json(
            "POST", "/api/auth/login", {"username": "admin", "password": "WrongPass!123"}
        )
        self.assert_error(status, data, 401, "invalid_credentials", "错误密码登录")

        # 停用账号 sales_old 不能登录 -> 403
        _, status, data, _ = self.login("sales_old", "Staff@123")
        self.assert_error(status, data, 403, "account_disabled", "停用账号登录")

        # 未登录访问客户 -> 401
        anon = ApiClient(self.base_url)
        status, data, _ = anon.json("GET", "/api/customers")
        self.assert_error(status, data, 401, "unauthorized", "未登录访问客户")

        # 健康检查公开
        status, data, _ = anon.json("GET", "/api/health")
        self.assertEqual(status, 200)
        self.assertTrue(data.get("ok"))

    # ==================================================================
    # 2. 权限隔离（客户可见范围 / 报表 / 用户管理）
    # ==================================================================
    def test_02_permission_scope(self):
        admin_data = self.admin_list()
        self.assertEqual(admin_data["pagination"]["total"], 30, "管理员应看到全部 30 个种子客户")
        self.assertEqual(admin_data["summary"]["total"], 30)
        self.assertEqual(len(admin_data["customers"]), 30)
        self.assertEqual(
            {c["team_id"] for c in admin_data["customers"]},
            {self.team1["id"], self.team2["id"]},
            "管理员应同时看到两个团队的客户",
        )

        # 业务账户：只能看到本人负责的客户
        status, sales_data = self.get("sales1", "/api/customers", {"page_size": 100})
        self.assertEqual(status, 200)
        self.assertEqual(sales_data["pagination"]["total"], 9, "sales1 应只看到自己负责的 9 个客户")
        self.assertEqual(sales_data["summary"]["total"], 9, "业务账户汇总数也应只统计本人客户")
        self.assertEqual({c["owner_id"] for c in sales_data["customers"]}, {self.uid("sales1")})

        # 显式按他人过滤也不能越权（owner/team 过滤后仍受本人范围约束）
        status, forced_owner = self.get(
            "sales1", "/api/customers", {"owner_id": self.uid("sales2"), "page_size": 100}
        )
        self.assertEqual(status, 200)
        self.assertEqual(forced_owner["pagination"]["total"], 0, "业务账户不能通过 owner_id 查看他人客户")
        self.assertEqual(forced_owner["customers"], [])
        status, forced_team = self.get(
            "sales1", "/api/customers", {"team_id": self.team2["id"], "page_size": 100}
        )
        self.assertEqual(status, 200)
        self.assertEqual(forced_team["pagination"]["total"], 0, "业务账户不能通过 team_id 越权查看")

        # 同团队 / 其他团队的客户详情一律不可越权访问
        same_team_customer = self.customer_map["United Trans Logistics"]  # sales2 负责
        other_team_customer = self.customer_map["Evergreen Home Goods"]  # sales3 负责（美东）
        self.assertEqual(same_team_customer["owner_id"], self.uid("sales2"))
        self.assertEqual(other_team_customer["team_id"], self.team2["id"])

        status, data = self.get("sales1", "/api/customers/%d" % same_team_customer["id"])
        self.assert_error(status, data, 403, "forbidden", "sales1 访问同团队他人客户")
        status, data = self.get("sales1", "/api/customers/%d" % other_team_customer["id"])
        self.assert_error(status, data, 403, "forbidden", "sales1 访问其他团队客户")
        status, data = self.api("sales1", "PUT", "/api/customers/%d" % same_team_customer["id"], {"contact_name": "越权编辑"})
        self.assert_error(status, data, 403, "forbidden", "sales1 编辑同团队他人客户")
        status, data = self.api("sales1", "DELETE", "/api/customers/%d" % same_team_customer["id"])
        self.assert_error(status, data, 403, "forbidden", "sales1 删除同团队他人客户")
        status, data = self.api(
            "sales1",
            "POST",
            "/api/customers/%d/followups" % same_team_customer["id"],
            {"method": "电话", "content": "越权跟进"},
        )
        self.assert_error(status, data, 403, "forbidden", "sales1 给同团队他人客户加跟进")

        # 管理员可访问任意业务账户的客户
        status, admin_detail = self.get("admin", "/api/customers/%d" % other_team_customer["id"])
        self.assertEqual(status, 200, "管理员应可访问任意业务账户负责的客户: %s" % admin_detail)
        self.assertEqual(admin_detail["customer"]["id"], other_team_customer["id"])

        # 业务账户不能按团队维度取报表
        status, data = self.get("sales1", "/api/reports", {"team_id": self.team2["id"]})
        self.assert_error(status, data, 403, "forbidden", "业务账户按团队筛选报表")

        # 业务账户不能访问账号管理 / 回收站 / 审计日志 / 导入记录
        for path in ("/api/users", "/api/customers/deleted", "/api/logs", "/api/imports"):
            status, data = self.get("sales1", path)
            self.assert_error(status, data, 403, "forbidden", "sales1 访问 %s" % path)
        status, data = self.api(
            "sales1", "POST", "/api/customers/reclaim", {"from_user_id": self.uid("sales2"), "to_owner_id": self.uid("sales1")}
        )
        self.assert_error(status, data, 403, "forbidden", "sales1 调用离职回收接口")

        # 业务账户只能把自己作为可分配负责人
        status, options = self.get("sales1", "/api/users/options")
        self.assertEqual(status, 200, "读取可分配用户失败: %s" % options)
        self.assertEqual({u["id"] for u in options["users"]}, {self.uid("sales1")}, "业务账户不可把客户分配给他人")

        # 未登录导出 -> 401
        anon = ApiClient(self.base_url)
        status, _, _ = anon.request("GET", "/api/customers/export")
        self.assertEqual(status, 401, "未登录导出应返回 401")

    # ==================================================================
    # 3. 报表统计口径
    # ==================================================================
    def test_03_reports(self):
        today = self.server_today()
        start = "2000-01-01"
        status, rep = self.get("admin", "/api/reports", {"from": start, "to": today})
        self.assertEqual(status, 200, "管理员报表失败: %s" % rep)
        summary = rep["summary"]
        self.assertEqual(summary["customer_total"], 30, "报表客户总数应为 30")
        self.assertEqual(
            summary["peer_count"] + summary["direct_count"],
            30,
            "同行 + 直客应等于客户总数（客户性质只有两类）",
        )
        self.assertEqual(
            summary["cooperating_count"] + summary["developing_count"],
            30,
            "已合作 + 未合作应等于客户总数",
        )
        self.assertGreater(summary["volume_total"], 0, "报表应汇总月均货量（TEU）")
        self.assertGreater(summary["gp_total"], 0, "报表应汇总月均毛利（USD）")
        self.assertEqual(sum(row["customer_total"] for row in rep["rows"]), summary["customer_total"])

        admin_customers = self.admin_list()["customers"]
        won_expected = sum(1 for c in admin_customers if c["stage"] == "稳定合作")
        self.assertEqual(summary["won_count"], won_expected, "won 应与客户表已成交数一致")
        status, won_list = self.get(
            "admin", "/api/customers", {"stage": "稳定合作", "page_size": 100}
        )
        self.assertEqual(won_list["pagination"]["total"], summary["won_count"])

        # followup_count 与 /api/followups 同日期范围条数一致（按报表成员逐个核对）
        expected_followups = 0
        for row in rep["rows"]:
            status, followups = self.get(
                "admin",
                "/api/followups",
                {"user_id": row["user_id"], "from": start, "to": today, "page_size": 100},
            )
            self.assertEqual(status, 200)
            expected_followups += followups["pagination"]["total"]
        self.assertEqual(summary["followup_count"], expected_followups, "followup_count 应与跟进记录条数一致")
        status, all_followups = self.get(
            "admin", "/api/followups", {"from": start, "to": today, "page_size": 100}
        )
        self.assertEqual(status, 200)
        self.assertEqual(summary["followup_count"], all_followups["pagination"]["total"])

        # 任务量与完成率口径：按任务创建时间、负责人统计
        for row in rep["rows"]:
            status, tasks = self.get(
                "admin",
                "/api/tasks",
                {"view": "all", "owner_id": row["user_id"], "page_size": 100},
            )
            self.assertEqual(status, 200)
            expected_total = len(tasks["tasks"])
            expected_done = sum(1 for t in tasks["tasks"] if t["status"] == "已完成")
            self.assertEqual(row["task_total"], expected_total, "报表任务总数不符 user=%s" % row["username"])
            self.assertEqual(row["task_done"], expected_done, "报表完成任务数不符 user=%s" % row["username"])
            expected_rate = round(expected_done * 100 / expected_total, 1) if expected_total else 0
            self.assertAlmostEqual(
                row["task_completion_rate"], expected_rate, places=1,
                msg="任务完成率不符 user=%s" % row["username"],
            )
        expected_summary_rate = (
            round(summary["task_done"] * 100 / summary["task_total"], 1) if summary["task_total"] else 0
        )
        self.assertAlmostEqual(summary["task_completion_rate"], expected_summary_rate, places=1)

        # 销售报表只含自己
        status, srep = self.get("sales1", "/api/reports", {"from": start, "to": today})
        self.assertEqual(status, 200)
        self.assertEqual(len(srep["rows"]), 1, "sales1 报表应只含自己一行")
        self.assertEqual(srep["rows"][0]["user_id"], self.uid("sales1"))
        sales_customers = self.get("sales1", "/api/customers", {"page_size": 100})[1]["customers"]
        self.assertEqual(srep["rows"][0]["customer_total"], len(sales_customers))
        status, sfollow = self.get(
            "admin",
            "/api/followups",
            {"user_id": self.uid("sales1"), "from": start, "to": today, "page_size": 100},
        )
        self.assertEqual(srep["rows"][0]["followup_count"], sfollow["pagination"]["total"])
        self.assertEqual(
            srep["rows"][0]["won_count"],
            sum(1 for c in sales_customers if c["stage"] == "稳定合作"),
        )

        # 业务账户不能按团队维度取报表
        status, data = self.get("sales1", "/api/reports", {"team_id": self.team1["id"], "from": start, "to": today})
        self.assert_error(status, data, 403, "forbidden", "业务账户按团队筛选报表")

        # 管理员按团队筛选（团队只作为统计分组）
        status, trep = self.get(
            "admin", "/api/reports", {"from": start, "to": today, "team_id": self.team1["id"]}
        )
        self.assertEqual(status, 200)
        self.assertEqual(trep["summary"]["customer_total"], 18)
        self.assertEqual(
            {r["username"] for r in trep["rows"]}, {"sales1", "sales2", "sales_old"}, "团队报表应只含该团队成员"
        )
        self.assertNotIn("admin", {r["username"] for r in trep["rows"]})
        status, trep2 = self.get(
            "admin", "/api/reports", {"from": start, "to": today, "team_id": self.team2["id"]}
        )
        self.assertEqual(status, 200)
        self.assertEqual(
            {r["username"] for r in trep2["rows"]}, {"sales3", "sales4"}
        )

        # 日期过滤：新增客户与跟进条数均按所选日期范围（以服务端日期为基准）
        server_today = datetime.datetime.strptime(self.server_today(), "%Y-%m-%d").date()
        date_from = (server_today - datetime.timedelta(days=75)).isoformat()
        date_to = (server_today - datetime.timedelta(days=45)).isoformat()
        member_ids = {row["user_id"] for row in rep["rows"]}
        expected_new = sum(
            1
            for c in admin_customers
            if date_from <= c["created_at"][:10] <= date_to and c["owner_id"] in member_ids
        )
        status, drep = self.get("admin", "/api/reports", {"from": date_from, "to": date_to})
        self.assertEqual(status, 200, "报表日期过滤失败: %s" % drep)
        self.assertEqual(sum(row["new_customers"] for row in drep["rows"]), expected_new, "日期范围内新增客户数不符")
        expected_follow_range = 0
        for row in drep["rows"]:
            status, followups = self.get(
                "admin",
                "/api/followups",
                {"user_id": row["user_id"], "from": date_from, "to": date_to, "page_size": 100},
            )
            expected_follow_range += followups["pagination"]["total"]
        self.assertEqual(drep["summary"]["followup_count"], expected_follow_range, "日期范围内跟进数不符")
        self.assertEqual(drep["filters"]["from"], date_from)
        self.assertEqual(drep["filters"]["to"], date_to)

    # ==================================================================
    # 4. 工作台
    # ==================================================================
    def test_04_dashboard(self):
        # 管理员：全公司概览（团队分组只作统计拆分）
        status, dash = self.get("admin", "/api/dashboard")
        self.assertEqual(status, 200, "admin 工作台失败: %s" % dash)
        self.assertEqual(dash["customer_summary"]["total"], 30, "admin 工作台客户总数应为 30")
        self.assertEqual(dash["scope_label"], "全公司")
        self.assertTrue(dash.get("team_summary"), "管理员工作台应包含全公司概览 team_summary")
        self.assertEqual(dash["team_summary"]["team_name"], "全公司")
        self.assertEqual(dash["team_summary"]["customers"], 30)
        self.assertEqual(len(dash.get("team_breakdown") or []), 2, "管理员工作台应给出两条团队分组统计")
        breakdown = {row["name"]: row for row in dash["team_breakdown"]}
        self.assertEqual(breakdown[self.team1["name"]]["customers"], 18)
        self.assertEqual(breakdown[self.team2["name"]]["customers"], 12)
        self.assertEqual(
            sum(row["customers"] for row in dash["team_breakdown"]), 30, "团队分组客户数应等于公司客户总数"
        )
        status, tasks = self.get("admin", "/api/tasks", {"view": "all", "page_size": 100})
        self.assertEqual(status, 200)
        for key, value in dash["task_summary"].items():
            self.assertEqual(
                value, tasks["summary"][key], "admin 工作台任务汇总(%s)应与任务列表汇总一致" % key
            )
        status, today_tasks = self.get("admin", "/api/tasks", {"view": "today", "page_size": 100})
        status2, overdue_tasks = self.get("admin", "/api/tasks", {"view": "overdue", "page_size": 100})
        self.assertEqual(dash["task_summary"]["today"], today_tasks["pagination"]["total"])
        self.assertEqual(dash["task_summary"]["overdue"], overdue_tasks["pagination"]["total"])

        # 业务账户：仅本人工作台，不含团队/全公司概览
        status, sdash = self.get("sales1", "/api/dashboard")
        self.assertEqual(status, 200, "sales1 工作台失败: %s" % sdash)
        self.assertEqual(sdash["customer_summary"]["total"], 9, "sales1 工作台客户总数应为 9")
        self.assertEqual(sdash["scope_label"], "我的客户")
        self.assertIsNone(sdash.get("team_summary"), "业务账户不应获得团队概览")
        self.assertEqual(sdash.get("team_breakdown"), [], "业务账户不应获得团队分组统计")
        status, stoday = self.get("sales1", "/api/tasks", {"view": "today", "page_size": 100})
        status, soverdue = self.get("sales1", "/api/tasks", {"view": "overdue", "page_size": 100})
        self.assertEqual(sdash["task_summary"]["today"], stoday["pagination"]["total"])
        self.assertEqual(sdash["task_summary"]["overdue"], soverdue["pagination"]["total"])
        for item in sdash["recent_customers"] + sdash["due_customers"]:
            self.assertEqual(item["owner_id"], self.uid("sales1"), "业务账户工作台混入了他人客户")

    # ==================================================================
    # 5. 客户性质校验与客户编号
    # ==================================================================
    def test_05_customer_validation(self):
        status, data = self.post_customer("admin", {"company_name": "QA 类型校验客户", "customer_type": "货代"})
        self.assert_error(status, data, 400, None, "非法客户性质")
        self.assertIn("客户性质", (data.get("error") or {}).get("message", ""))

        status, data = self.post_customer("admin", {"customer_type": "同行"})
        self.assert_error(status, data, 400, None, "缺少公司名称")
        self.assertIn("公司名称", (data.get("error") or {}).get("message", ""))

        status, data = self.post_customer("admin", {"company_name": "QA 缺少类型客户"})
        self.assert_error(status, data, 400, None, "缺少客户性质")

        status, data = self.post_customer(
            "admin", {"company_name": "QA 验收客户 A", "customer_type": "同行", "remark": "验收测试"}
        )
        self.assertEqual(status, 200, "创建客户失败: %s" % data)
        cid = data["id"]
        code = data["code"]
        year = self.server_now().year
        self.assertRegex(code, r"^MX-\d{4}-\d{4}$", "客户编号格式应为 MX-年份-序号")
        self.assertEqual(code, "MX-%d-%04d" % (year, cid), "客户编号应由系统按年份与自增序号生成")
        status, detail = self.get("admin", "/api/customers/%d" % cid)
        self.assertEqual(status, 200)
        self.assertEqual(detail["customer"]["company_name"], "QA 验收客户 A")
        self.assertEqual(detail["customer"]["customer_type"], "同行")
        self.assertEqual(detail["customer"]["code"], code)
        self.assertEqual(detail["customer"]["stage"], "待联系")

        self.assertEqual(self.admin_list()["pagination"]["total"], 31, "新增客户后管理员总数应为 31")
        type(self).created_customer_id = cid
        type(self).created_customer_code = code

    def post_customer(self, user, body):
        return self.api(user, "POST", "/api/customers", body)

    # ==================================================================
    # 6. 搜索 / 筛选 / 排序 / 分页
    # ==================================================================
    def test_06_search_filter_sort_pagination(self):
        base = self.admin_list()["customers"]
        base_ids = {c["id"] for c in base}
        self.assertGreaterEqual(len(base), 31)

        # --- 搜索：公司名 / 联系人 / 电话（三字段统一搜索）
        def matches(customer, keyword):
            keyword = keyword.lower()
            return any(
                keyword in str(customer.get(field, "")).lower()
                for field in ("company_name", "contact_name", "phone")
            )

        for keyword in ("Pacific", "Michael Chen", "415-555-0132"):
            expected = {c["id"] for c in base if matches(c, keyword)}
            self.assertTrue(expected, "测试数据应能命中搜索关键词 %s" % keyword)
            status, data = self.get("admin", "/api/customers", {"search": keyword, "page_size": 100})
            self.assertEqual(status, 200)
            self.assertEqual(data["pagination"]["total"], len(expected), "搜索 %r 数量不符" % keyword)
            self.assertEqual({c["id"] for c in data["customers"]}, expected, "搜索 %r 结果不符" % keyword)

        # --- 筛选：类型/阶段/等级/来源/负责人/团队
        cases = [
            {"customer_type": "同行"},
            {"level": "重点"},
            {"stage": "稳定合作"},
            {"source": "展会"},
            {"owner_id": self.uid("sales2")},
            {"team_id": self.team2["id"]},
        ]
        field_for_case = {
            "customer_type": "customer_type",
            "level": "level",
            "stage": "stage",
            "source": "source",
            "owner_id": "owner_id",
            "team_id": "team_id",
        }
        for case in cases:
            status, data = self.get("admin", "/api/customers", {**case, "page_size": 100})
            self.assertEqual(status, 200, "筛选失败: %s" % case)
            key, value = next(iter(case.items()))
            expected = {c["id"] for c in base if c[field_for_case[key]] == value}
            self.assertEqual(data["pagination"]["total"], len(expected), "筛选 %s 数量不符" % case)
            self.assertEqual({c["id"] for c in data["customers"]}, expected, "筛选 %s 结果不符" % case)

        # --- follow=pending / overdue（与列表 is_pending/is_overdue 口径一致）
        for follow, flag in (("pending", "is_pending"), ("overdue", "is_overdue")):
            status, data = self.get("admin", "/api/customers", {"follow": follow, "page_size": 100})
            self.assertEqual(status, 200)
            expected = {c["id"] for c in base if c.get(flag)}
            self.assertEqual(data["pagination"]["total"], len(expected), "follow=%s 数量不符" % follow)
            self.assertEqual({c["id"] for c in data["customers"]}, expected)
            self.assertTrue(all(c.get(flag) for c in data["customers"]))

        # --- 排序：created_at / last_follow_at 升降序
        for sort in ("created_at", "last_follow_at"):
            status, asc = self.get(
                "admin", "/api/customers", {"sort": sort, "order": "asc", "page_size": 100}
            )
            self.assertEqual(status, 200)
            values = [c[sort] for c in asc["customers"]]
            if sort == "created_at":
                self.assertEqual(values, sorted(values), "created_at 升序失败")
            else:
                non_null = [v for v in values if v]
                self.assertEqual(non_null, sorted(non_null), "last_follow_at 升序失败")
            status, desc = self.get(
                "admin", "/api/customers", {"sort": sort, "order": "desc", "page_size": 100}
            )
            values = [c[sort] for c in desc["customers"]]
            if sort == "created_at":
                self.assertEqual(values, sorted(values, reverse=True), "created_at 降序失败")
            else:
                non_null = [v for v in values if v]
                self.assertEqual(non_null, sorted(non_null, reverse=True), "last_follow_at 降序失败")

        # --- 分页
        total = len(base)
        seen_ids = set()
        page_size = 10
        pages = (total + page_size - 1) // page_size
        for page in range(1, pages + 1):
            status, data = self.get(
                "admin", "/api/customers", {"page": page, "page_size": page_size}
            )
            self.assertEqual(status, 200)
            self.assertEqual(data["pagination"]["total"], total)
            self.assertEqual(data["pagination"]["pages"], pages)
            self.assertEqual(data["pagination"]["page"], page)
            page_ids = {c["id"] for c in data["customers"]}
            self.assertFalse(page_ids & seen_ids, "分页结果不应重复")
            seen_ids |= page_ids
        self.assertEqual(seen_ids, base_ids, "分页合并结果应等于全部客户")

        status, data = self.get("admin", "/api/customers", {"page": 99, "page_size": page_size})
        self.assertEqual(status, 200)
        self.assertEqual(data["customers"], [])
        self.assertEqual(data["pagination"]["total"], total)

    # ==================================================================
    # 7. 跟进记录
    # ==================================================================
    def test_07_followups(self):
        cid = self.customer_id("Golden Gate Freight Inc.")
        status, detail = self.get("sales1", "/api/customers/%d" % cid)
        self.assertEqual(status, 200)
        before_count = len(detail["followups"])
        self.assertTrue(detail["customer"]["last_follow_at"])

        now = self.server_now()
        first_time = fmt(now - datetime.timedelta(hours=2))
        second_time = fmt(now - datetime.timedelta(minutes=5))
        next_time = fmt(now + datetime.timedelta(days=5))

        status, data = self.api(
            "sales1",
            "POST",
            "/api/customers/%d/followups" % cid,
            {
                "follow_time": first_time,
                "method": "电话",
                "content": "QA 跟进一：确认本月出货计划",
                "feedback": "客户反馈稳定",
                "result": "已约下周报价",
                "next_plan": "准备阶梯报价",
                "next_follow_at": next_time,
            },
        )
        self.assertEqual(status, 200, "新增第一条跟进失败: %s" % data)
        first_id = data["id"]

        status, data = self.api(
            "sales1",
            "POST",
            "/api/customers/%d/followups" % cid,
            {
                "follow_time": second_time,
                "method": "微信",
                "content": "QA 跟进二：发送报价单",
            },
        )
        self.assertEqual(status, 200, "新增第二条跟进失败: %s" % data)
        second_id = data["id"]

        status, detail = self.get("sales1", "/api/customers/%d" % cid)
        self.assertEqual(status, 200)
        followups = detail["followups"]
        self.assertEqual(len(followups), before_count + 2, "连续新增的两条跟进均应保留")
        self.assertEqual(followups[0]["id"], second_id, "跟进列表应按时间倒序，最新在前")
        self.assertEqual(followups[1]["id"], first_id)
        self.assertEqual(followups[0]["content"], "QA 跟进二：发送报价单")
        self.assertEqual(followups[1]["content"], "QA 跟进一：确认本月出货计划")
        self.assertEqual(detail["customer"]["last_follow_at"], second_time, "客户最近跟进时间应更新")
        self.assertEqual(detail["customer"]["next_follow_at"], next_time, "填写下次跟进时间后客户应同步")

        # 未来跟进时间被拒绝
        status, data = self.api(
            "sales1",
            "POST",
            "/api/customers/%d/followups" % cid,
            {
                "follow_time": fmt(now + datetime.timedelta(days=2)),
                "method": "电话",
                "content": "未来的跟进应被拒绝",
            },
        )
        self.assert_error(status, data, 400, None, "未来跟进时间")
        status, detail = self.get("sales1", "/api/customers/%d" % cid)
        self.assertEqual(len(detail["followups"]), before_count + 2, "被拒绝的跟进不应写入")
        self.assertEqual(detail["customer"]["next_follow_at"], next_time)

        type(self).followup_customer_id = cid
        type(self).followup_ids = [first_id, second_id]
        type(self).followup_last_time = second_time

    # ==================================================================
    # 8. 阶段变更历史
    # ==================================================================
    def test_08_stage_history(self):
        cid = self.customer_id("Golden Gate Freight Inc.")
        status, detail = self.get("sales1", "/api/customers/%d" % cid)
        old_stage = detail["customer"]["stage"]
        old_history_len = len(detail["stage_history"])

        status, data = self.api("sales1", "POST", "/api/customers/%d/stage" % cid, {"stage": "需求确认"})
        self.assertEqual(status, 200, "阶段变更失败: %s" % data)

        status, detail = self.get("sales1", "/api/customers/%d" % cid)
        self.assertEqual(status, 200)
        self.assertEqual(detail["customer"]["stage"], "需求确认")
        self.assertEqual(len(detail["stage_history"]), old_history_len + 1, "阶段变更应写入一条历史")
        entry = detail["stage_history"][-1]
        self.assertEqual(entry["from_stage"], old_stage)
        self.assertEqual(entry["to_stage"], "需求确认")
        self.assertEqual(entry["operator_id"], self.uid("sales1"))
        self.assertEqual(entry["operator_name"], self.users["sales1"]["name"])
        self.assertTrue(entry["changed_at"], "阶段历史应记录变更时间")

        # 重复设置同一阶段应被拒绝
        status, data = self.api("sales1", "POST", "/api/customers/%d/stage" % cid, {"stage": "需求确认"})
        self.assert_error(status, data, 400, None, "重复设置相同阶段")

        # 非法阶段值
        status, data = self.api("sales1", "POST", "/api/customers/%d/stage" % cid, {"stage": "已签约"})
        self.assert_error(status, data, 400, None, "非法阶段值")

        # 编辑接口修改阶段也应写入历史
        status, data = self.api("sales1", "PUT", "/api/customers/%d" % cid, {"stage": "已报价"})
        self.assertEqual(status, 200, "编辑阶段失败: %s" % data)
        self.assertTrue(data.get("stage_changed"))
        status, detail = self.get("sales1", "/api/customers/%d" % cid)
        self.assertEqual(detail["customer"]["stage"], "已报价")
        entry = detail["stage_history"][-1]
        self.assertEqual(entry["from_stage"], "需求确认")
        self.assertEqual(entry["to_stage"], "已报价")
        type(self).stage_customer_id = cid

    # ==================================================================
    # 9. 客户转交
    # ==================================================================
    def test_09_transfer(self):
        cid = self.customer_id("United Trans Logistics")  # 种子数据中由 sales2 负责
        status, before = self.get("admin", "/api/customers/%d" % cid)
        self.assertEqual(status, 200)
        self.assertEqual(before["customer"]["owner_id"], self.uid("sales2"))
        self.assertEqual(before["customer"]["original_developer_id"], self.uid("sales2"))
        followup_count = len(before["followups"])
        self.assertGreater(followup_count, 0, "转交前客户应已有历史跟进")

        status, data = self.api(
            "admin",
            "POST",
            "/api/customers/%d/transfer" % cid,
            {"to_owner_id": self.uid("sales1"), "reason": "QA 验收：管理员转交客户"},
        )
        self.assertEqual(status, 200, "管理员转交客户失败: %s" % data)

        status, after = self.get("admin", "/api/customers/%d" % cid)
        self.assertEqual(status, 200)
        customer = after["customer"]
        self.assertEqual(customer["owner_id"], self.uid("sales1"), "转交后负责人应更新")
        self.assertEqual(customer["team_id"], self.team1["id"], "转交后团队应保持正确")
        self.assertEqual(
            customer["original_developer_id"], self.uid("sales2"), "转交后原始开发人不应变化"
        )
        self.assertEqual(len(after["followups"]), followup_count, "转交后历史跟进应完整保留")
        self.assertEqual(len(after["transfers"]), 1, "应新增一条转交记录")
        transfer = after["transfers"][0]
        self.assertEqual(transfer["from_owner_id"], self.uid("sales2"))
        self.assertEqual(transfer["to_owner_id"], self.uid("sales1"))
        self.assertEqual(transfer["operator_id"], self.uid("admin"))
        self.assertEqual(transfer["reason"], "QA 验收：管理员转交客户")
        self.assertTrue(transfer["transferred_at"], "转交记录应包含时间")
        self.assertEqual(transfer["from_owner_name"], self.users["sales2"]["name"])
        self.assertEqual(transfer["to_owner_name"], self.users["sales1"]["name"])

        # 业务账户尝试转交（本人客户也不行）-> 403
        other_cid = self.customer_id("Golden Gate Freight Inc.")
        status, data = self.api(
            "sales1",
            "POST",
            "/api/customers/%d/transfer" % other_cid,
            {"to_owner_id": self.uid("sales2"), "reason": "业务账户越权转交"},
        )
        self.assert_error(status, data, 403, "forbidden", "业务账户尝试转交")

        # 业务账户不能把客户转给自己（仍是转交动作）-> 403
        status, data = self.api(
            "sales1",
            "POST",
            "/api/customers/%d/transfer" % other_cid,
            {"to_owner_id": self.uid("sales1"), "reason": "业务账户自转"},
        )
        self.assert_error(status, data, 403, "forbidden", "业务账户自转客户")

        # 管理员可以把客户转交给任意启用业务账户（即使跨团队）
        team1_cid = self.customer_id("Pioneer Auto Parts")  # sales2 负责，属于美西
        status, data = self.api(
            "admin",
            "POST",
            "/api/customers/%d/transfer" % team1_cid,
            {"to_owner_id": self.uid("sales3"), "reason": "QA 验收：跨团队转交"},
        )
        self.assertEqual(status, 200, "管理员跨团队转交失败: %s" % data)
        status, moved = self.get("admin", "/api/customers/%d" % team1_cid)
        self.assertEqual(status, 200)
        self.assertEqual(moved["customer"]["owner_id"], self.uid("sales3"), "跨团队转交后负责人应更新")
        self.assertEqual(moved["customer"]["team_id"], self.team2["id"], "跨团队转交后团队归属应随负责人更新")
        # 转回原负责人，保持后续用例的种子数据假设不变
        status, data = self.api(
            "admin",
            "POST",
            "/api/customers/%d/transfer" % team1_cid,
            {"to_owner_id": self.uid("sales2"), "reason": "QA 验收：转回原负责人"},
        )
        self.assertEqual(status, 200, "转回原负责人失败: %s" % data)
        status, back = self.get("admin", "/api/customers/%d" % team1_cid)
        self.assertEqual(back["customer"]["owner_id"], self.uid("sales2"))
        self.assertEqual(back["customer"]["team_id"], self.team1["id"])

        # 未指定负责人 -> 400
        status, data = self.api("admin", "POST", "/api/customers/%d/transfer" % team1_cid, {})
        self.assert_error(status, data, 400, None, "转交缺少负责人")

        type(self).transferred_customer_id = cid

    # ==================================================================
    # 10. 离职员工客户回收
    # ==================================================================
    def test_10_reclaim(self):
        sales_old_id = self.uid("sales_old")
        status, before = self.get(
            "admin", "/api/customers", {"owner_id": sales_old_id, "page_size": 100}
        )
        self.assertEqual(status, 200)
        self.assertEqual(before["pagination"]["total"], 2, "sales_old 名下应有 2 个待回收客户")
        snapshots = {}
        for customer in before["customers"]:
            status, detail = self.get("admin", "/api/customers/%d" % customer["id"])
            self.assertEqual(status, 200)
            snapshots[customer["id"]] = {
                "followup_count": len(detail["followups"]),
                "last_follow_at": detail["customer"]["last_follow_at"],
                "original_developer_id": detail["customer"]["original_developer_id"],
            }
        sales1_before = self.get("sales1", "/api/customers", {"page_size": 100})[1]["pagination"]["total"]

        status, data = self.api(
            "admin",
            "POST",
            "/api/customers/reclaim",
            {
                "from_user_id": sales_old_id,
                "to_owner_id": self.uid("sales1"),
                "reason": "QA 验收：离职员工客户回收",
            },
        )
        self.assertEqual(status, 200, "管理员离职回收失败: %s" % data)
        self.assertEqual(data["count"], 2, "应回收 2 个客户")

        sales1_after = self.get("sales1", "/api/customers", {"page_size": 100})[1]["pagination"]["total"]
        self.assertEqual(sales1_after, sales1_before + 2, "回收后客户应转给 sales1")

        status, remaining = self.get(
            "admin", "/api/customers", {"owner_id": sales_old_id, "page_size": 100}
        )
        self.assertEqual(remaining["pagination"]["total"], 0, "回收后原负责人名下应无客户")

        for cid, snap in snapshots.items():
            status, detail = self.get("admin", "/api/customers/%d" % cid)
            self.assertEqual(status, 200)
            customer = detail["customer"]
            self.assertEqual(customer["owner_id"], self.uid("sales1"))
            self.assertEqual(customer["team_id"], self.team1["id"])
            self.assertEqual(
                customer["original_developer_id"], snap["original_developer_id"], "回收不应改变原始开发人"
            )
            self.assertEqual(len(detail["followups"]), snap["followup_count"], "回收后历史跟进应完整")
            self.assertEqual(detail["customer"]["last_follow_at"], snap["last_follow_at"], "回收不应改变最近跟进时间")
            self.assertEqual(len(detail["transfers"]), 1)
            transfer = detail["transfers"][0]
            self.assertEqual(transfer["from_owner_id"], sales_old_id)
            self.assertEqual(transfer["to_owner_id"], self.uid("sales1"))
            self.assertEqual(transfer["operator_id"], self.uid("admin"))
            self.assertIn("离职", transfer["reason"])

        # 业务账户无权回收
        status, data = self.api(
            "sales1",
            "POST",
            "/api/customers/reclaim",
            {"from_user_id": sales_old_id, "to_owner_id": self.uid("sales1")},
        )
        self.assert_error(status, data, 403, "forbidden", "业务账户回收客户")

        # 管理员可跨团队回收：用一次性业务账户 + 其名下客户验证，不影响种子数据
        status, data = self.api(
            "admin",
            "POST",
            "/api/users",
            {
                "username": "qa_reclaim_staff",
                "name": "QA 回收账户",
                "role": "staff",
                "password": "Staff@123",
                "team_id": self.team2["id"],
            },
        )
        self.assertEqual(status, 200, "创建回收测试业务账户失败: %s" % data)
        reclaim_uid = data["id"]
        status, created = self.post_customer(
            "admin",
            {"company_name": "QA 跨团队回收客户", "customer_type": "直客", "owner_id": reclaim_uid},
        )
        self.assertEqual(status, 200, "为回收测试账户创建客户失败: %s" % created)
        status, data = self.api(
            "admin",
            "POST",
            "/api/customers/reclaim",
            {"from_user_id": reclaim_uid, "to_owner_id": self.uid("sales1"), "reason": "QA 验收：跨团队回收"},
        )
        self.assertEqual(status, 200, "管理员跨团队回收失败: %s" % data)
        self.assertEqual(data["count"], 1, "跨团队回收应转移 1 个客户")
        status, moved = self.get("admin", "/api/customers/%d" % created["id"])
        self.assertEqual(status, 200)
        self.assertEqual(moved["customer"]["owner_id"], self.uid("sales1"), "跨团队回收后客户应归属新负责人")
        self.assertEqual(moved["customer"]["team_id"], self.team1["id"], "跨团队回收后团队应随负责人更新")
        self.assertEqual(moved["transfers"][0]["reason"], "QA 验收：跨团队回收")
        self.assertEqual(moved["transfers"][0]["operator_id"], self.uid("admin"))

        # 原负责人与接收负责人相同 -> 不产生转交
        status, data = self.api(
            "admin",
            "POST",
            "/api/customers/reclaim",
            {"from_user_id": self.uid("sales1"), "to_owner_id": self.uid("sales1")},
        )
        self.assertEqual(status, 200, "同负责人回收应成功返回: %s" % data)
        self.assertEqual(data["count"], 0, "原负责人与接收负责人相同时不应产生转交")

    # ==================================================================
    # 11. 任务四个视图 / 完成 / 重新打开 / 跨团队隔离
    # ==================================================================
    def test_11_tasks(self):
        now = self.server_now()
        today_str = now.strftime("%Y-%m-%d")
        due_today = now.strftime("%Y-%m-%d 23:59:00")
        due_upcoming = (now + datetime.timedelta(days=3)).strftime("%Y-%m-%d 10:00:00")
        due_overdue = (now - datetime.timedelta(days=2)).strftime("%Y-%m-%d 10:00:00")
        created = {}
        for key, title, due in (
            ("today", "QA 今日任务 %s" % int(now.timestamp()), due_today),
            ("upcoming", "QA 未来任务 %s" % int(now.timestamp()), due_upcoming),
            ("overdue", "QA 逾期任务 %s" % int(now.timestamp()), due_overdue),
        ):
            status, data = self.api(
                "sales1",
                "POST",
                "/api/tasks",
                {"title": title, "description": "验收测试任务", "due_at": due},
            )
            self.assertEqual(status, 200, "创建任务失败: %s" % data)
            created[key] = {"id": data["id"], "title": title, "due": due}

        def task_ids(view):
            status, data = self.get("sales1", "/api/tasks", {"view": view, "page_size": 100})
            self.assertEqual(status, 200, "任务视图 %s 失败: %s" % (view, data))
            return data

        all_tasks = task_ids("all")
        pending_today = {
            t["id"]
            for t in all_tasks["tasks"]
            if t["status"] == "待处理" and t["due_at"][:10] == today_str
        }
        pending_future = {
            t["id"]
            for t in all_tasks["tasks"]
            if t["status"] == "待处理" and t["due_at"][:10] > today_str
        }
        pending_overdue = {
            t["id"]
            for t in all_tasks["tasks"]
            if t["status"] == "待处理" and t["due_at"][:10] < today_str
        }

        today_view = task_ids("today")
        self.assertEqual({t["id"] for t in today_view["tasks"]}, pending_today, "today 视图结果不符")
        self.assertEqual(today_view["pagination"]["total"], len(pending_today))
        upcoming_view = task_ids("upcoming")
        self.assertEqual({t["id"] for t in upcoming_view["tasks"]}, pending_future, "upcoming 视图结果不符")
        overdue_view = task_ids("overdue")
        self.assertEqual({t["id"] for t in overdue_view["tasks"]}, pending_overdue, "overdue 视图结果不符")

        self.assertIn(created["today"]["id"], pending_today)
        self.assertIn(created["upcoming"]["id"], pending_future)
        self.assertIn(created["overdue"]["id"], pending_overdue)

        # 完成任务
        tid = created["today"]["id"]
        status, data = self.api("sales1", "POST", "/api/tasks/%d/complete" % tid)
        self.assertEqual(status, 200, "完成任务失败: %s" % data)
        status, data = self.get("sales1", "/api/tasks", {"view": "all", "page_size": 100})
        task = next(t for t in data["tasks"] if t["id"] == tid)
        self.assertEqual(task["status"], "已完成")
        self.assertTrue(task["completed_at"], "完成任务应写入 completed_at")
        self.assertFalse(task["is_overdue"])
        status, completed = self.get("sales1", "/api/tasks", {"view": "completed", "page_size": 100})
        self.assertIn(tid, {t["id"] for t in completed["tasks"]}, "完成任务应出现在 completed 视图")
        status, today_view = self.get("sales1", "/api/tasks", {"view": "today", "page_size": 100})
        self.assertNotIn(tid, {t["id"] for t in today_view["tasks"]}, "已完成任务不应出现在 today 视图")

        # 重新打开
        status, data = self.api("sales1", "POST", "/api/tasks/%d/reopen" % tid)
        self.assertEqual(status, 200, "重新打开任务失败: %s" % data)
        status, data = self.get("sales1", "/api/tasks", {"view": "all", "page_size": 100})
        task = next(t for t in data["tasks"] if t["id"] == tid)
        self.assertEqual(task["status"], "待处理")
        self.assertIsNone(task["completed_at"], "重新打开后 completed_at 应清空")
        status, today_view = self.get("sales1", "/api/tasks", {"view": "today", "page_size": 100})
        self.assertIn(tid, {t["id"] for t in today_view["tasks"]})

        # 业务账户只能看到本人的任务：即使显式按他人过滤也不会泄露
        status, data = self.get(
            "sales1", "/api/tasks", {"view": "all", "owner_id": self.uid("sales3"), "page_size": 100}
        )
        self.assertEqual(status, 200, "业务账户读取任务失败: %s" % data)
        if data["tasks"]:
            self.assertEqual(
                {t["owner_id"] for t in data["tasks"]}, {self.uid("sales1")}, "业务账户不应看到他人任务（owner 过滤）"
            )
            self.assertNotIn(self.uid("sales3"), {t["owner_id"] for t in data["tasks"]})

        status, own_tasks = self.get("sales1", "/api/tasks", {"view": "all", "page_size": 100})
        self.assertEqual(status, 200)
        self.assertTrue(own_tasks["tasks"], "sales1 应有自己的任务")
        for task in own_tasks["tasks"]:
            self.assertEqual(task["owner_id"], self.uid("sales1"), "业务账户任务列表混入他人任务")

        # 管理员可看到全部任务（公司级）
        status, all_tasks = self.get("admin", "/api/tasks", {"view": "all", "page_size": 100})
        self.assertEqual(status, 200)
        self.assertGreater(
            len(all_tasks["tasks"]), len(own_tasks["tasks"]), "管理员任务范围应大于单个业务账户"
        )
        self.assertGreater(
            len({t["owner_id"] for t in all_tasks["tasks"]}), 1, "管理员任务应覆盖多个业务账户"
        )

        # 业务账户不能把任务指派给他人：owner_id 会被服务端收敛为本人
        status, data = self.api(
            "sales1",
            "POST",
            "/api/tasks",
            {
                "title": "QA 越权指派任务",
                "owner_id": self.uid("sales2"),
                "due_at": self.server_now().strftime("%Y-%m-%d 10:00:00"),
            },
        )
        self.assertEqual(status, 200, "创建任务失败: %s" % data)
        status, own_after = self.get("sales1", "/api/tasks", {"view": "all", "page_size": 100})
        self.assertEqual(status, 200)
        hinted = next((t for t in own_after["tasks"] if t["id"] == data["id"]), None)
        self.assertIsNotNone(hinted, "业务账户创建的任务应归属本人")
        self.assertEqual(hinted["owner_id"], self.uid("sales1"), "业务账户创建任务只能归属本人")
        self.api("admin", "DELETE", "/api/tasks/%d" % data["id"])

        type(self).task_ids = [created[key]["id"] for key in created]
        type(self).task_today_id = created["today"]["id"]
        type(self).task_today_title = created["today"]["title"]
        type(self).task_titles = [created[key]["title"] for key in created]

    # ==================================================================
    # 12. 软删除与恢复
    # ==================================================================
    def test_12_soft_delete_restore(self):
        status, data = self.post_customer(
            "admin", {"company_name": "QA 删除恢复客户", "customer_type": "直客"}
        )
        self.assertEqual(status, 200, "创建删除测试客户失败: %s" % data)
        cid = data["id"]
        now = self.server_now()
        status, data = self.api(
            "admin",
            "POST",
            "/api/customers/%d/followups" % cid,
            {
                "follow_time": fmt(now - datetime.timedelta(hours=1)),
                "method": "电话",
                "content": "QA 删除前跟进记录",
            },
        )
        self.assertEqual(status, 200, "创建删除测试跟进失败: %s" % data)
        followup_id = data["id"]

        status, data = self.api("admin", "DELETE", "/api/customers/%d" % cid)
        self.assertEqual(status, 200, "管理员软删除客户失败: %s" % data)

        status, data = self.get("admin", "/api/customers", {"search": "QA 删除恢复客户", "page_size": 100})
        self.assertEqual(status, 200)
        self.assertEqual(data["pagination"]["total"], 0, "已删除客户不应出现在客户列表")
        status, data = self.get("admin", "/api/customers/%d" % cid)
        self.assert_error(status, data, 404, "not_found", "已删除客户详情")

        status, deleted = self.get("admin", "/api/customers/deleted", {"search": "QA 删除恢复客户", "page_size": 100})
        self.assertEqual(status, 200)
        self.assertEqual(deleted["pagination"]["total"], 1, "回收站应包含已删除客户")
        self.assertEqual(deleted["customers"][0]["id"], cid)

        # 业务账户无权删除
        other_cid = self.customer_id("Golden Gate Freight Inc.")
        status, data = self.api("sales1", "DELETE", "/api/customers/%d" % other_cid)
        self.assert_error(status, data, 403, "forbidden", "业务账户删除客户")

        # 恢复
        status, data = self.api("admin", "POST", "/api/customers/%d/restore" % cid)
        self.assertEqual(status, 200, "恢复客户失败: %s" % data)
        status, detail = self.get("admin", "/api/customers/%d" % cid)
        self.assertEqual(status, 200, "恢复后客户详情应可访问")
        self.assertEqual(detail["customer"]["company_name"], "QA 删除恢复客户")
        self.assertIsNone(detail["customer"]["deleted_at"])
        self.assertIn(followup_id, {f["id"] for f in detail["followups"]}, "恢复后历史跟进应存在")
        status, data = self.get("admin", "/api/customers", {"search": "QA 删除恢复客户", "page_size": 100})
        self.assertEqual(data["pagination"]["total"], 1, "恢复后客户应回到列表")
        status, deleted = self.get("admin", "/api/customers/deleted", {"search": "QA 删除恢复客户", "page_size": 100})
        self.assertEqual(deleted["pagination"]["total"], 0, "恢复后应退出回收站")

        type(self).deleted_customer_id = cid
        type(self).deleted_customer_followup_id = followup_id

    # ==================================================================
    # 13. Excel 模板 / 导出 / 导入
    # ==================================================================
    def test_13_excel(self):
        from openpyxl import load_workbook as _load

        # ---- 下载模板
        status, raw, headers = self.get_binary("sales1", "/api/customers/import/template")
        self.assertEqual(status, 200, "下载导入模板失败")
        self.assertIn("spreadsheetml", headers.get("Content-Type", ""), "模板应为 xlsx")
        workbook = _load(io.BytesIO(raw))
        self.assertIn("客户数据", workbook.sheetnames, "模板应包含“客户数据”工作表")
        self.assertIn("填写说明", workbook.sheetnames, "模板应包含“填写说明”工作表")
        template_ws = workbook["客户数据"]
        template_headers = [cell.value for cell in template_ws[1]]
        self.assertIn("公司名称*", template_headers)
        self.assertIn("客户性质*", template_headers)
        self.assertIn("合作状态", template_headers)
        self.assertIn("开发阶段", template_headers)
        self.assertIn("月均货量", template_headers)
        self.assertIn("合作船司", template_headers)
        self.assertNotIn("主营航线", template_headers, "取消主营航线后模板不应再出现该列")
        self.assertNotIn("常用箱型", template_headers, "取消服务/箱型后模板不应再出现该列")

        # ---- 导出（sales1 仅自己权限范围）
        status, raw, headers = self.get_binary("sales1", "/api/customers/export")
        self.assertEqual(status, 200, "业务账户导出失败")
        export_wb = _load(io.BytesIO(raw))
        self.assertIn("客户数据", export_wb.sheetnames)
        export_ws = export_wb["客户数据"]
        self.assertEqual(export_ws.cell(row=1, column=1).value, "客户编号")
        exported_companies = {
            export_ws.cell(row=r, column=2).value for r in range(2, export_ws.max_row + 1)
        }
        sales_customers = self.get("sales1", "/api/customers", {"page_size": 100})[1]["customers"]
        self.assertEqual(
            export_ws.max_row - 1, len(sales_customers), "导出 xlsx 数据行数应等于该账号权限客户数"
        )
        self.assertEqual(exported_companies, {c["company_name"] for c in sales_customers})

        # ---- 管理员导出为全公司范围（跨团队）
        status, raw, headers = self.get_binary("admin", "/api/customers/export")
        self.assertEqual(status, 200, "管理员导出失败")
        admin_wb = _load(io.BytesIO(raw))
        admin_ws = admin_wb["客户数据"]
        admin_customers = self.admin_list()["customers"]
        self.assertEqual(admin_ws.max_row - 1, len(admin_customers), "管理员导出条数应等于全公司客户数")
        admin_rows = [[cell.value for cell in row] for row in admin_ws.iter_rows(min_row=2)]
        self.assertEqual(
            {row[1] for row in admin_rows},
            {c["company_name"] for c in admin_customers},
            "管理员导出应包含全部客户",
        )
        exported_teams = {row[25] for row in admin_rows}
        self.assertTrue(
            {self.team1["name"], self.team2["name"]} <= exported_teams, "管理员导出应覆盖两个团队"
        )
        # 业务账户导出的客户集合必须是全公司客户集合的真子集
        self.assertTrue(
            exported_companies < {c["company_name"] for c in admin_customers},
            "业务账户导出范围应小于全公司范围",
        )

        # ---- 未登录导出
        anon = ApiClient(self.base_url)
        status, _, _ = anon.request("GET", "/api/customers/export")
        self.assertEqual(status, 401, "未登录导出应 401")

        # ---- 构造导入文件（覆盖正常/错误/重复/文件内重复/越权负责人）
        before_total = self.admin_list()["pagination"]["total"]
        wb = Workbook()
        ws = wb.active
        ws.title = "客户数据"
        ws.append(template_headers)

        def add_row(company=None, ctype=None, phone=None, contact=None, owner=None):
            values = {name: None for name in template_headers}
            values["公司名称*"] = company
            values["客户性质*"] = ctype
            values["联系电话"] = phone
            values["联系人"] = contact
            values["负责人用户名"] = owner
            ws.append([values[name] for name in template_headers])

        add_row(company="QA Import Alpha", ctype="同行", phone="+1 999-000-0001", contact="Alice")
        add_row(company=None, ctype="直客")
        add_row(company="QA Import Beta", ctype="货代")
        add_row(company="Pacific Bridge Logistics", ctype="同行", phone="+1 999-000-0002")
        add_row(company="QA Import Gamma", ctype="直客", phone="+1 415-555-0132")
        add_row(company="QA Import Delta", ctype="直客", phone="+1 999-000-0003")
        add_row(company="QA Import Delta", ctype="直客", phone="+1 999-000-0004")
        add_row(company="QA Import Epsilon", ctype="直客", phone="+1 999-000-0005", owner="sales3")

        buf = io.BytesIO()
        wb.save(buf)
        content = base64.b64encode(buf.getvalue()).decode("ascii")
        filename = "qa_import_%d.xlsx" % int(time.time())
        status, preview = self.api(
            "sales1",
            "POST",
            "/api/customers/import/preview",
            {"filename": filename, "content_base64": content},
        )
        self.assertEqual(status, 200, "导入预览失败: %s" % preview)
        self.assertEqual(preview["counts"], {"total": 8, "ok": 2, "duplicate": 3, "error": 3}, "预览统计不符")
        rows = preview["rows"]
        self.assertEqual([r["status"] for r in rows], [
            "ok", "error", "error", "duplicate", "duplicate", "ok", "duplicate", "error",
        ], "预览行状态不符")
        for row in rows:
            if row["status"] in ("duplicate", "error"):
                self.assertTrue(row["reasons"], "预览应标明 duplicate/error 原因")
            if row["status"] == "duplicate":
                self.assertTrue(any("重复" in reason for reason in row["reasons"]))
        error_text = " ".join(" ".join(r["reasons"]) for r in rows if r["status"] == "error")
        self.assertIn("公司名称", error_text)
        self.assertIn("客户性质", error_text)
        self.assertIn("不可分配", error_text)
        self.assertTrue(any("模板内" in reason for row in rows for reason in row["reasons"]), "应识别本文件内重复")

        # ---- 确认导入（疑似重复 skip）
        status, result = self.api(
            "sales1",
            "POST",
            "/api/customers/import/confirm",
            {"draft_id": preview["draft_id"], "duplicate_action": "skip"},
        )
        self.assertEqual(status, 200, "确认导入失败: %s" % result)
        self.assertEqual(result["success"], 2, "确认导入成功数不符")
        self.assertEqual(result["skipped"], 3, "确认导入跳过数不符")
        self.assertEqual(result["failed"], 3, "确认导入失败数不符")

        after_total = self.admin_list()["pagination"]["total"]
        self.assertEqual(after_total, before_total + 2, "导入后数据库客户数应增加 2")

        status, imported = self.get("admin", "/api/customers", {"search": "QA Import", "page_size": 100})
        self.assertEqual(imported["pagination"]["total"], 2, "导入的客户应可查询到")
        for customer in imported["customers"]:
            self.assertEqual(customer["owner_id"], self.uid("sales1"), "业务账户导入只能归自己")
            self.assertEqual(customer["team_id"], self.team1["id"])
            self.assertTrue(customer["code"].startswith("MX-"), "导入客户应自动生成编号")

        # ---- 导入日志 /api/imports
        status, imports = self.get("admin", "/api/imports", {"page_size": 100})
        self.assertEqual(status, 200, "读取导入记录失败: %s" % imports)
        record = next((i for i in imports["imports"] if i["filename"] == filename), None)
        self.assertIsNotNone(record, "导入记录应出现在 /api/imports")
        self.assertEqual(record["user_name"], self.users["sales1"]["name"], "导入记录应包含操作人")
        self.assertTrue(record["created_at"], "导入记录应包含时间")
        self.assertEqual(record["total_rows"], 8)
        self.assertEqual(record["success_rows"], 2)
        self.assertEqual(record["failed_rows"], 3)
        self.assertEqual(record["duplicate_rows"], 3)
        self.assertEqual(record["status"], "committed")
        self.assertEqual(record["detail"].get("duplicate_action"), "skip")

        type(self).import_filename = filename
        type(self).import_customer_ids = [c["id"] for c in imported["customers"]]

    # ==================================================================
    # 14. 审计日志
    # ==================================================================
    def test_14_audit_logs(self):
        # 为“编辑”动作补一次真实编辑
        cid = self.customer_id("Golden Gate Freight Inc.")
        status, data = self.api(
            "sales1", "PUT", "/api/customers/%d" % cid, {"contact_name": "QA 编辑联系人"}
        )
        self.assertEqual(status, 200, "编辑客户失败: %s" % data)

        expected_actions = [
            "create_customer",
            "update_customer",
            "stage_change",
            "transfer_customer",
            "delete_customer",
            "restore_customer",
            "import_customers",
        ]
        for action in expected_actions:
            status, logs = self.get("admin", "/api/logs", {"action": action, "page_size": 100})
            self.assertEqual(status, 200, "读取审计日志失败: %s" % logs)
            self.assertGreaterEqual(logs["pagination"]["total"], 1, "/api/logs 缺少动作记录: %s" % action)
            entry = logs["logs"][0]
            self.assertEqual(entry["action"], action)
            self.assertTrue(entry["entity_type"], "审计日志应包含对象类型")
            self.assertTrue(entry["created_at"], "审计日志应包含时间")
            self.assertIsInstance(entry["detail"], dict, "审计日志 detail 应为对象")

        # 阶段变更 / 转交记录应能在客户详情日志中看到
        status, detail = self.get("admin", "/api/customers/%d" % self.stage_customer_id)
        self.assertEqual(status, 200)
        actions = {log["action"] for log in detail["logs"]}
        self.assertIn("stage_change", actions, "客户详情日志应包含阶段变更")
        status, detail = self.get("admin", "/api/customers/%d" % self.transferred_customer_id)
        self.assertEqual(status, 200)
        actions = {log["action"] for log in detail["logs"]}
        self.assertIn("transfer_customer", actions, "客户详情日志应包含转交记录")

        # 导入日志的操作人应为 sales1
        status, logs = self.get("admin", "/api/logs", {"action": "import_customers", "page_size": 100})
        self.assertTrue(
            any(log["actor_name"] == self.users["sales1"]["name"] for log in logs["logs"]),
            "导入日志应记录操作人",
        )
        self.assertEqual(logs["logs"][0]["detail"].get("success"), 2)

        # 业务账户无权访问审计日志
        status, data = self.get("sales1", "/api/logs")
        self.assert_error(status, data, 403, "forbidden", "业务账户访问审计日志")

    # ==================================================================
    # 15. 持久化（重启服务后数据仍在）
    # ==================================================================
    def test_15_persistence(self):
        created_cid = self.created_customer_id
        status, before_detail = self.get("admin", "/api/customers/%d" % created_cid)
        self.assertEqual(status, 200)
        before_company = before_detail["customer"]["company_name"]
        before_code = before_detail["customer"]["code"]
        status, follow_detail = self.get("admin", "/api/customers/%d" % self.followup_customer_id)
        before_followup_ids = {f["id"] for f in follow_detail["followups"]}
        for fid in self.followup_ids:
            self.assertIn(fid, before_followup_ids)
        task_id = self.task_today_id
        task_title = self.task_today_title

        # 关闭服务，使用同一个 CRM_DB_PATH 重新启动
        self.stop_server()
        self.start_server()
        self.bootstrap()

        status, data = self.get("admin", "/api/customers/%d" % created_cid)
        self.assertEqual(status, 200, "重启后新建客户应仍存在")
        self.assertEqual(data["customer"]["company_name"], before_company)
        self.assertEqual(data["customer"]["code"], before_code)

        status, data = self.get("admin", "/api/customers/%d" % self.followup_customer_id)
        self.assertEqual(status, 200)
        self.assertTrue(
            {fid for fid in self.followup_ids} <= {f["id"] for f in data["followups"]},
            "重启后新增的跟进记录应仍存在",
        )

        status, data = self.get(
            "admin",
            "/api/tasks",
            {"view": "all", "owner_id": self.uid("sales1"), "page_size": 100},
        )
        self.assertEqual(status, 200)
        persisted = [t for t in data["tasks"] if t["id"] == task_id]
        self.assertEqual(len(persisted), 1, "重启后新建任务应仍存在")
        self.assertEqual(persisted[0]["title"], task_title)

        status, imported = self.get("admin", "/api/customers", {"search": "QA Import", "page_size": 100})
        self.assertEqual(imported["pagination"]["total"], 2, "重启后导入的客户应仍存在")
        self.assertTrue(os.path.getsize(self.db_path) > 0, "数据库文件应被持久化")

    # ==================================================================
    # 16. 前端静态资源安全
    # ==================================================================
    def test_16_static_assets_security(self):
        files = []
        static_dir = os.path.join(ROOT, "static")
        for dirpath, _dirnames, filenames in os.walk(static_dir):
            for filename in filenames:
                if filename.endswith((".js", ".html", ".css", ".json", ".map")):
                    files.append(os.path.join(dirpath, filename))
        root_index = os.path.join(ROOT, "index.html")
        if os.path.isfile(root_index):
            files.append(root_index)
        self.assertTrue(files, "未找到前端静态文件")
        content = ""
        for path in files:
            with open(path, "r", encoding="utf-8", errors="ignore") as fh:
                content += fh.read() + "\n"
        lowered = content.lower()
        forbidden = [
            "pbkdf2",
            "password_hash",
            "hash_password",
            "verify_password",
            "crm_db_path",
            "crm_data_dir",
            "crm.db",
            "session_secret",
            "secret_key",
            "sqlite3",
        ]
        for word in forbidden:
            self.assertNotIn(
                word, lowered, "前端静态文件不应包含数据库/密钥敏感信息: %s" % word
            )
        self.assertNotIn("crm.db", lowered)
        # 静态资源应通过登录后的同源接口访问数据（未登录访问导出/导入均为 401）
        anon = ApiClient(self.base_url)
        status, _, _ = anon.request("GET", "/api/customers/export")
        self.assertEqual(status, 401, "未登录导出应 401")
        status, _, _ = anon.request("GET", "/api/imports")
        self.assertEqual(status, 401, "未登录导入记录应 401")

        # 前端不应内置任何登录口令：账号密码只允许出现在后端环境变量里。
        # 前端只应通过 /api/config 读取演示账号，不得把任何口令写进静态文件。
        # 后端进程的 cwd 是 ROOT 时才加过 sys.path，这里显式补一次。
        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))
        from server.config import DEMO_ADMIN_PASSWORD, DEMO_STAFF_PASSWORD
        for word in (TEST_ADMIN_PASSWORD, DEMO_ADMIN_PASSWORD, DEMO_STAFF_PASSWORD):
            self.assertNotIn(word, content, "前端静态文件不应内置登录口令: %s" % word)

    # ==================================================================
    # 17. 回归：管理员名下客户/跟进必须进入报表汇总（D1 修复验证）
    # ==================================================================
    def test_17_admin_owned_report_consistency(self):
        # 管理员创建客户不传 owner_id，默认归属管理员本人（team_id 为空）
        status, data = self.post_customer(
            "admin", {"company_name": "QA 管理员自有客户", "customer_type": "直客"}
        )
        self.assertEqual(status, 200, "管理员创建客户失败: %s" % data)
        cid = data["id"]
        status, detail = self.get("admin", "/api/customers/%d" % cid)
        self.assertEqual(status, 200)
        self.assertEqual(detail["customer"]["owner_id"], self.uid("admin"), "未指定负责人时应默认归属创建人")
        self.assertIsNone(detail["customer"]["team_id"])

        now = self.server_now()
        status, follow = self.api(
            "admin",
            "POST",
            "/api/customers/%d/followups" % cid,
            {
                "follow_time": fmt(now - datetime.timedelta(minutes=10)),
                "method": "电话",
                "content": "QA 管理员本人跟进（报表一致性）",
            },
        )
        self.assertEqual(status, 200, "管理员新增跟进失败: %s" % follow)

        start = "2000-01-01"
        today = self.server_today()
        status, customers = self.get("admin", "/api/customers", {"page_size": 100})
        self.assertEqual(status, 200)
        list_total = customers["pagination"]["total"]
        status, dash = self.get("admin", "/api/dashboard")
        self.assertEqual(status, 200)
        self.assertEqual(
            dash["customer_summary"]["total"], list_total, "工作台客户总数应与客户列表一致"
        )

        status, rep = self.get("admin", "/api/reports", {"from": start, "to": today})
        self.assertEqual(status, 200, "管理员报表失败: %s" % rep)
        summary = rep["summary"]
        self.assertEqual(
            summary["customer_total"], list_total, "报表 customer_total 应与客户列表一致（含管理员名下客户）"
        )
        self.assertEqual(summary["peer_count"] + summary["direct_count"], list_total)
        self.assertEqual(summary["cooperating_count"] + summary["developing_count"], list_total)

        # 管理员应作为报表成员出现，且其客户/跟进计入报表
        admin_rows = [row for row in rep["rows"] if row["username"] == "admin"]
        self.assertEqual(len(admin_rows), 1, "管理员报表应包含 admin 行（公司级统计）")
        admin_row = admin_rows[0]
        self.assertEqual(admin_row["user_id"], self.uid("admin"))
        owner_admin = [
            c for c in customers["customers"] if c["owner_id"] == self.uid("admin")
        ]
        self.assertEqual(admin_row["customer_total"], len(owner_admin), "管理员行客户数应与客户列表一致")
        self.assertGreaterEqual(admin_row["customer_total"], 1)

        status, all_followups = self.get(
            "admin", "/api/followups", {"from": start, "to": today, "page_size": 100}
        )
        self.assertEqual(status, 200)
        self.assertEqual(
            summary["followup_count"],
            all_followups["pagination"]["total"],
            "报表 followup_count 应与跟进记录总数一致（含管理员跟进）",
        )
        status, admin_followups = self.get(
            "admin",
            "/api/followups",
            {"user_id": self.uid("admin"), "from": start, "to": today, "page_size": 100},
        )
        self.assertEqual(status, 200)
        self.assertEqual(admin_row["followup_count"], admin_followups["pagination"]["total"])
        self.assertGreaterEqual(admin_row["followup_count"], 1)

        # 管理员行任务口径同样与任务列表一致
        status, admin_tasks = self.get(
            "admin", "/api/tasks", {"view": "all", "owner_id": self.uid("admin"), "page_size": 100}
        )
        self.assertEqual(status, 200)
        self.assertEqual(admin_row["task_total"], len(admin_tasks["tasks"]))

        # 团队维度报表不包含管理员（管理员只在公司级报表中出现）
        status, trep = self.get(
            "admin", "/api/reports", {"from": start, "to": today, "team_id": self.team1["id"]}
        )
        self.assertEqual(status, 200)
        self.assertEqual(
            {row["username"] for row in trep["rows"]}, {"sales1", "sales2", "sales_old"},
            "团队报表应只含该团队成员",
        )
        self.assertNotIn("admin", {row["username"] for row in trep["rows"]})
        # 业务账户报表仍只含自己
        status, srep = self.get("sales1", "/api/reports", {"from": start, "to": today})
        self.assertEqual(status, 200)
        self.assertEqual(len(srep["rows"]), 1)

    # ==================================================================
    # 18. 回归：keep-alive 下写请求的 body 必须被消费，不能污染下一条请求
    # ==================================================================
    def test_18_keepalive_request_body_consumed(self):
        import http.client

        cookie = next(
            cookie.value for cookie in self.clients["admin"].jar if cookie.name == "crm_session"
        )
        cookie_header = {"Cookie": "crm_session=%s" % cookie}
        body = json.dumps({"ignored": "keep-alive body residue"}).encode("utf-8")
        json_headers = {**cookie_header, "Content-Type": "application/json", "Content-Length": str(len(body))}
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)

        def roundtrip(method, path, payload=None):
            headers = dict(json_headers)
            if payload is None:
                payload = b""
                headers = dict(cookie_header)
            conn.request(method, path, body=payload, headers=headers)
            resp = conn.getresponse()
            raw = resp.read()
            return resp.status, raw

        try:
            # 完成任务接口的 handler 不读取 body；修复前残留 JSON 会污染同一连接的下一条请求
            tid = self.task_today_id
            status, raw = roundtrip("POST", "/api/tasks/%d/complete" % tid, body)
            self.assertEqual(status, 200, "keep-alive 完成任务失败: %s" % raw[:200])
            status, raw = roundtrip("GET", "/api/health")
            self.assertEqual(status, 200, "写请求 body 残留污染了同一连接上的下一条请求")
            self.assertTrue(parse_json(raw).get("ok"))

            status, raw = roundtrip("POST", "/api/tasks/%d/reopen" % tid, body)
            self.assertEqual(status, 200, "keep-alive 重新打开任务失败: %s" % raw[:200])
            status, raw = roundtrip("GET", "/api/health")
            self.assertEqual(status, 200, "reopen 的 body 未被消费，污染下一条请求")
            self.assertTrue(parse_json(raw).get("ok"))

            # DELETE 接口同样不读取 body
            now = self.server_now()
            status, data = self.api(
                "admin",
                "POST",
                "/api/tasks",
                {
                    "title": "QA keep-alive 删除任务",
                    "due_at": (now + datetime.timedelta(days=1)).strftime("%Y-%m-%d 10:00:00"),
                },
            )
            self.assertEqual(status, 200, "创建 keep-alive 测试任务失败: %s" % data)
            status, raw = roundtrip("DELETE", "/api/tasks/%d" % data["id"], body)
            self.assertEqual(status, 200, "keep-alive 删除任务失败: %s" % raw[:200])
            status, raw = roundtrip("GET", "/api/health")
            self.assertEqual(status, 200, "DELETE 的 body 未被消费，污染下一条请求")
            self.assertTrue(parse_json(raw).get("ok"))
        finally:
            conn.close()

    # ==================================================================
    # 19. 回归：Excel 导入预览识别“模板内电话/邮箱重复”（新增增强）
    # ==================================================================
    def test_19_excel_template_internal_duplicate(self):
        from openpyxl import Workbook as _Workbook
        from openpyxl import load_workbook as _load

        # 复用标准模板表头，保证列名与后端解析一致
        status, raw, _headers = self.get_binary("sales1", "/api/customers/import/template")
        self.assertEqual(status, 200, "下载导入模板失败")
        template_headers = [cell.value for cell in _load(io.BytesIO(raw))["客户数据"][1]]

        def build_file(rows):
            workbook = _Workbook()
            worksheet = workbook.active
            worksheet.title = "客户数据"
            worksheet.append(template_headers)
            for item in rows:
                values = {name: None for name in template_headers}
                values.update(item)
                worksheet.append([values[name] for name in template_headers])
            buffer = io.BytesIO()
            workbook.save(buffer)
            return base64.b64encode(buffer.getvalue()).decode("ascii")

        def preview_and_skip(filename, content):
            status, preview = self.api(
                "sales1",
                "POST",
                "/api/customers/import/preview",
                {"filename": filename, "content_base64": content},
            )
            self.assertEqual(status, 200, "导入预览失败: %s" % preview)
            status, result = self.api(
                "sales1",
                "POST",
                "/api/customers/import/confirm",
                {"draft_id": preview["draft_id"], "duplicate_action": "skip"},
            )
            self.assertEqual(status, 200, "确认导入失败: %s" % result)
            return preview, result

        stamp = int(time.time() * 1000)

        # ---- 场景 A：同一文件第 2、3 行电话相同（公司不同）→ 第 3 行 duplicate
        phone_prefix = "QA InFile Phone %d" % stamp
        shared_phone = "+1 888-777-0001"
        content = build_file(
            [
                {"公司名称*": phone_prefix + " One", "客户性质*": "同行", "联系电话": shared_phone},
                {"公司名称*": phone_prefix + " Two", "客户性质*": "直客", "联系电话": shared_phone},
            ]
        )
        before_total = self.admin_list()["pagination"]["total"]
        preview, result = preview_and_skip("qa_infile_phone_%d.xlsx" % stamp, content)
        self.assertEqual(
            preview["counts"], {"total": 2, "ok": 1, "duplicate": 1, "error": 0},
            "模板内电话重复应只识别第 3 行且不产生 error",
        )
        rows = preview["rows"]
        self.assertEqual([row["row_number"] for row in rows], [2, 3])
        self.assertEqual(rows[0]["status"], "ok", "第 2 行应可导入")
        self.assertEqual(rows[1]["status"], "duplicate", "第 3 行与第 2 行电话相同应标记 duplicate")
        phone_reasons = " ".join(rows[1]["reasons"])
        self.assertIn(
            "模板内第 2 行电话重复", phone_reasons, "重复原因应指向模板内第 2 行电话"
        )
        self.assertEqual(result["success"], 1, "确认 skip 时只应导入第 2 行")
        self.assertEqual(result["skipped"], 1, "电话重复行应被跳过")
        self.assertEqual(result["failed"], 0)
        after_total = self.admin_list()["pagination"]["total"]
        self.assertEqual(after_total, before_total + 1, "确认 skip 后数据库应只增加 1 个客户")
        status, imported = self.get("admin", "/api/customers", {"search": phone_prefix, "page_size": 100})
        self.assertEqual(status, 200)
        self.assertEqual(imported["pagination"]["total"], 1, "重复行不应写入数据库")
        self.assertEqual(imported["customers"][0]["company_name"], phone_prefix + " One")
        self.assertEqual(imported["customers"][0]["owner_id"], self.uid("sales1"))

        # ---- 场景 B：同一文件第 2、3 行邮箱相同（公司不同）→ 第 3 行 duplicate
        email_prefix = "QA InFile Email %d" % stamp
        shared_email = "qa.infile.%d@example.com" % stamp
        content = build_file(
            [
                {"公司名称*": email_prefix + " One", "客户性质*": "直客", "邮箱": shared_email},
                {"公司名称*": email_prefix + " Two", "客户性质*": "同行", "邮箱": shared_email},
            ]
        )
        before_total = self.admin_list()["pagination"]["total"]
        preview, result = preview_and_skip("qa_infile_email_%d.xlsx" % stamp, content)
        self.assertEqual(
            preview["counts"], {"total": 2, "ok": 1, "duplicate": 1, "error": 0},
            "模板内邮箱重复应只识别第 3 行且不产生 error",
        )
        rows = preview["rows"]
        self.assertEqual(rows[0]["status"], "ok")
        self.assertEqual(rows[1]["status"], "duplicate", "第 3 行与第 2 行邮箱相同应标记 duplicate")
        email_reasons = " ".join(rows[1]["reasons"])
        self.assertIn(
            "模板内第 2 行邮箱重复", email_reasons, "重复原因应指向模板内第 2 行邮箱"
        )
        self.assertEqual(result["success"], 1, "确认 skip 时只应导入第 2 行")
        self.assertEqual(result["skipped"], 1)
        self.assertEqual(result["failed"], 0)
        after_total = self.admin_list()["pagination"]["total"]
        self.assertEqual(after_total, before_total + 1, "确认 skip 后数据库应只增加 1 个客户")
        status, imported = self.get("admin", "/api/customers", {"search": email_prefix, "page_size": 100})
        self.assertEqual(status, 200)
        self.assertEqual(imported["pagination"]["total"], 1, "邮箱重复行不应写入数据库")
        self.assertEqual(imported["customers"][0]["company_name"], email_prefix + " One")

    # ==================================================================
    # 20. 回归：软删除客户不计入报表跟进；恢复时同批次关联任务一并恢复
    # ==================================================================
    def test_20_soft_delete_report_and_restore_tasks(self):
        start = "2000-01-01"
        today = self.server_today()

        def report_snapshot():
            status, rep = self.get("admin", "/api/reports", {"from": start, "to": today})
            self.assertEqual(status, 200, "管理员报表失败: %s" % rep)
            status, followups = self.get(
                "admin", "/api/followups", {"from": start, "to": today, "page_size": 100}
            )
            self.assertEqual(status, 200)
            return {
                "summary": rep["summary"]["followup_count"],
                "trend": sum(bucket["followups"] for bucket in rep["trend"]),
                "method": sum(item["count"] for item in rep["method_distribution"]),
                "list": followups["pagination"]["total"],
            }

        def assert_followup_consistency(snapshot, label):
            for key in ("trend", "method", "list"):
                self.assertEqual(
                    snapshot[key],
                    snapshot["summary"],
                    "%s：报表/趋势/方式分布/跟进列表的跟进口径应一致（%s vs summary）" % (label, key),
                )

        base = report_snapshot()
        assert_followup_consistency(base, "基线")

        # ---- 构造：客户 + 跟进 + 两条关联任务（其中一条在客户删除前单独删除）
        status, created = self.post_customer(
            "admin", {"company_name": "QA 删除报表客户", "customer_type": "直客"}
        )
        self.assertEqual(status, 200, "创建客户失败: %s" % created)
        cid = created["id"]
        now = self.server_now()
        status, follow = self.api(
            "admin",
            "POST",
            "/api/customers/%d/followups" % cid,
            {
                "follow_time": fmt(now - datetime.timedelta(minutes=5)),
                "method": "电话",
                "content": "QA 软删除报表口径跟进",
            },
        )
        self.assertEqual(status, 200, "新增跟进失败: %s" % follow)
        fid = follow["id"]

        due = (now + datetime.timedelta(days=2)).strftime("%Y-%m-%d 10:00:00")
        task_ids = {}
        for key, title in (("keep", "QA 删除关联任务一"), ("separate", "QA 删除关联任务二")):
            status, task = self.api(
                "admin",
                "POST",
                "/api/tasks",
                {"title": title, "customer_id": cid, "due_at": due},
            )
            self.assertEqual(status, 200, "创建关联任务失败: %s" % task)
            task_ids[key] = task["id"]

        with_followup = report_snapshot()
        self.assertEqual(
            with_followup["summary"], base["summary"] + 1, "新增跟进后报表 followup_count 应 +1"
        )
        assert_followup_consistency(with_followup, "新增跟进后")

        status, detail = self.get("admin", "/api/customers/%d" % cid)
        self.assertEqual(status, 200)
        self.assertIn(fid, {item["id"] for item in detail["followups"]})
        status, tasks = self.get("admin", "/api/tasks", {"view": "all", "page_size": 100})
        self.assertEqual(status, 200)
        self.assertTrue(
            {task_ids["keep"], task_ids["separate"]} <= {task["id"] for task in tasks["tasks"]},
            "客户删除前两条关联任务都应可见",
        )

        # ---- 先单独删除一条任务（形成不同的 deleted_at 批次）；等到服务端时钟跨秒，
        #      保证随后客户删除的 deleted_at 与该任务不同批次。
        status, data = self.api("admin", "DELETE", "/api/tasks/%d" % task_ids["separate"])
        self.assertEqual(status, 200, "单独删除任务失败: %s" % data)
        batch_time = self.server_now()
        deadline = time.time() + 10
        while time.time() < deadline and self.server_now() <= batch_time:
            time.sleep(0.2)
        self.assertGreater(self.server_now(), batch_time, "服务端时间未跨秒，无法构造不同删除批次")

        # ---- 删除客户：客户隐藏、任务一并隐藏、报表跟进回落到基线
        status, data = self.api("admin", "DELETE", "/api/customers/%d" % cid)
        self.assertEqual(status, 200, "删除客户失败: %s" % data)
        status, data = self.get("admin", "/api/customers/%d" % cid)
        self.assert_error(status, data, 404, "not_found", "已删除客户详情")
        status, data = self.get("admin", "/api/customers", {"search": "QA 删除报表客户", "page_size": 100})
        self.assertEqual(data["pagination"]["total"], 0, "已删除客户不应出现在客户列表")
        status, deleted = self.get(
            "admin", "/api/customers/deleted", {"search": "QA 删除报表客户", "page_size": 100}
        )
        self.assertEqual(deleted["pagination"]["total"], 1, "回收站应包含已删除客户")

        status, tasks = self.get(
            "admin", "/api/tasks", {"view": "all", "search": "QA 删除关联任务", "page_size": 100}
        )
        self.assertEqual(status, 200)
        self.assertEqual(tasks["pagination"]["total"], 0, "客户删除后其关联任务应一并隐藏")

        after_delete = report_snapshot()
        self.assertEqual(
            after_delete["summary"],
            base["summary"],
            "已软删除客户的跟进不应计入报表 followup_count",
        )
        assert_followup_consistency(after_delete, "软删除客户后")

        # ---- 回收站恢复：客户、同批次任务、跟进全部恢复；单独删除的任务不回来
        status, data = self.api("admin", "POST", "/api/customers/%d/restore" % cid)
        self.assertEqual(status, 200, "恢复客户失败: %s" % data)
        status, detail = self.get("admin", "/api/customers/%d" % cid)
        self.assertEqual(status, 200, "恢复后客户应可访问")
        self.assertIsNone(detail["customer"]["deleted_at"])
        self.assertIn(fid, {item["id"] for item in detail["followups"]}, "恢复后历史跟进应存在")
        status, data = self.get("admin", "/api/customers", {"search": "QA 删除报表客户", "page_size": 100})
        self.assertEqual(data["pagination"]["total"], 1, "恢复后客户应回到列表")

        status, tasks = self.get("admin", "/api/tasks", {"view": "all", "page_size": 100})
        self.assertEqual(status, 200)
        visible_task_ids = {task["id"] for task in tasks["tasks"]}
        self.assertIn(
            task_ids["keep"], visible_task_ids, "恢复客户时同批次软删除的关联任务应一并恢复"
        )
        self.assertNotIn(
            task_ids["separate"],
            visible_task_ids,
            "恢复客户不应恢复另一批次单独删除的任务",
        )
        status, tasks = self.get(
            "admin", "/api/tasks", {"view": "all", "search": "QA 删除关联任务", "page_size": 100}
        )
        self.assertEqual(tasks["pagination"]["total"], 1, "搜索应只看到同批次恢复的那条任务")

        restored = report_snapshot()
        self.assertEqual(
            restored["summary"], base["summary"] + 1, "恢复客户后报表 followup_count 应回升"
        )
        assert_followup_consistency(restored, "恢复客户后")

    # ==================================================================
    # 21. 管理员对业务账户的管理（增删改 / 重置密码 / 权限配置）
    # ==================================================================
    def test_21_account_management(self):
        perm_keys = [
            "customer_create",
            "customer_edit",
            "customer_delete",
            "customer_followup",
            "customer_import",
            "customer_export",
            "task_manage",
            "report_view",
        ]
        username = "qa_acct_%d" % int(time.time())
        password_a = "QaStaff@123"
        password_b = "QaStaff@456"

        # ---- 账号类型校验：只允许 admin / staff
        status, data = self.api(
            "admin",
            "POST",
            "/api/users",
            {"username": username + "_bad", "name": "QA 非法类型", "role": "manager", "password": password_a},
        )
        self.assert_error(status, data, 400, None, "创建账号使用非法类型")
        self.assertIn("账号类型", (data.get("error") or {}).get("message", ""))
        status, data = self.api(
            "admin",
            "POST",
            "/api/users",
            {"username": username, "name": "QA 业务账户", "role": "staff", "password": "1234567"},
        )
        self.assert_error(status, data, 400, None, "初始密码过短")
        status, data = self.api(
            "admin",
            "POST",
            "/api/users",
            {"username": "admin", "name": "重名账号", "role": "staff", "password": password_a},
        )
        self.assert_error(status, data, 400, None, "登录账号重复")

        # ---- 创建业务账户（默认权限 + 指定团队）
        status, created = self.api(
            "admin",
            "POST",
            "/api/users",
            {
                "username": username,
                "name": "QA 业务账户",
                "role": "staff",
                "password": password_a,
                "team_id": self.team1["id"],
                "phone": "13900000001",
                "email": "%s@example.com" % username,
            },
        )
        self.assertEqual(status, 200, "创建业务账户失败: %s" % created)
        staff_id = created["id"]

        status, listing = self.get("admin", "/api/users", {"search": username})
        self.assertEqual(status, 200)
        account = next((u for u in listing["users"] if u["id"] == staff_id), None)
        self.assertIsNotNone(account, "新建业务账户应出现在账号列表")
        self.assertEqual(account["role"], "staff")
        self.assertEqual(account["role_label"], "业务账户")
        self.assertEqual(account["team_id"], self.team1["id"])
        self.assertTrue(account["permissions"], "业务账户应返回权限明细")
        self.assertEqual(set(account["permissions"].keys()), set(perm_keys))
        self.assertGreaterEqual(account["permission_count"], 1)
        self.assertEqual(len(listing["permission_items"]), len(perm_keys), "账号列表应下发可配置权限项")

        # ---- 新账号可登录，且无法访问账号管理接口
        staff_client, status, data, _ = self.login(username, password_a)
        self.assertEqual(status, 200, "新建业务账户登录失败: %s" % data)
        self.assertEqual(data["user"]["role"], "staff")
        self.clients[username] = staff_client
        status, data = self.api(username, "GET", "/api/users")
        self.assert_error(status, data, 403, "forbidden", "业务账户访问账号管理")
        status, data = self.api(
            username, "PUT", "/api/users/%d/permissions" % staff_id, {"permissions": {k: True for k in perm_keys}}
        )
        self.assert_error(status, data, 403, "forbidden", "业务账户自行提权")

        # ---- 业务账户创建客户（默认有权限）
        status, customer = self.api(
            username, "POST", "/api/customers", {"company_name": "QA 权限测试客户 %s" % username, "customer_type": "直客"}
        )
        self.assertEqual(status, 200, "业务账户创建客户失败: %s" % customer)
        cid = customer["id"]
        status, detail = self.get("admin", "/api/customers/%d" % cid)
        self.assertEqual(detail["customer"]["owner_id"], staff_id, "业务账户创建客户应归属本人")

        # ---- 管理员收回权限：全部关闭
        status, updated = self.api(
            "admin",
            "PUT",
            "/api/users/%d/permissions" % staff_id,
            {"permissions": {k: False for k in perm_keys}},
        )
        self.assertEqual(status, 200, "配置业务账户权限失败: %s" % updated)
        self.assertEqual(updated["permissions"], {k: False for k in perm_keys})
        status, meta = self.api(username, "GET", "/api/meta")
        self.assertEqual(status, 200)
        self.assertFalse(meta["permissions"]["can_create_customer"], "关闭权限后 meta 应立即反映")
        self.assertFalse(meta["permissions"]["can_import"])
        self.assertFalse(meta["permissions"]["can_manage_tasks"])

        status, data = self.api(
            username, "POST", "/api/customers", {"company_name": "QA 无权限建客户", "customer_type": "直客"}
        )
        self.assert_error(status, data, 403, "permission_denied", "无 customer_create 权限时创建客户")
        status, data = self.api(username, "PUT", "/api/customers/%d" % cid, {"remark": "无权限编辑"})
        self.assert_error(status, data, 403, "permission_denied", "无 customer_edit 权限时编辑客户")
        status, data = self.api(
            username,
            "POST",
            "/api/customers/%d/followups" % cid,
            {"method": "电话", "content": "无权限跟进"},
        )
        self.assert_error(status, data, 403, "permission_denied", "无 customer_followup 权限时新增跟进")
        status, data = self.api(
            username, "POST", "/api/tasks", {"title": "QA 无权限任务", "due_at": self.server_now().strftime("%Y-%m-%d 10:00:00")}
        )
        self.assert_error(status, data, 403, "permission_denied", "无 task_manage 权限时创建任务")
        status, data = self.get(username, "/api/reports")
        self.assert_error(status, data, 403, "permission_denied", "无 report_view 权限时查看报表")
        # 查看客户详情本身不受权限项影响
        status, detail = self.get(username, "/api/customers/%d" % cid)
        self.assertEqual(status, 200, "业务账户查看本人客户不应被权限项拦截")

        # ---- 只开放「编辑 + 跟进」，其余仍关闭
        status, updated = self.api(
            "admin",
            "PUT",
            "/api/users/%d/permissions" % staff_id,
            {"permissions": {"customer_edit": True, "customer_followup": True}},
        )
        self.assertEqual(status, 200, "增量配置权限失败: %s" % updated)
        self.assertTrue(updated["permissions"]["customer_edit"])
        self.assertTrue(updated["permissions"]["customer_followup"])
        self.assertFalse(updated["permissions"]["customer_create"], "未提交的权限项应保持关闭")
        status, data = self.api(username, "PUT", "/api/customers/%d" % cid, {"remark": "已获编辑权限"})
        self.assertEqual(status, 200, "开放编辑权限后应可编辑: %s" % data)
        status, data = self.api(
            username,
            "POST",
            "/api/customers/%d/followups" % cid,
            {"method": "电话", "content": "已获跟进权限"},
        )
        self.assertEqual(status, 200, "开放跟进权限后应可新增跟进: %s" % data)
        status, data = self.api(
            username, "POST", "/api/customers", {"company_name": "QA 仍无建客户权限", "customer_type": "直客"}
        )
        self.assert_error(status, data, 403, "permission_denied", "未开放创建权限时仍不可建客户")

        # ---- 未知权限项 / 非法格式
        status, data = self.api(
            "admin", "PUT", "/api/users/%d/permissions" % staff_id, {"permissions": {"customer_unknown": True}}
        )
        self.assert_error(status, data, 400, None, "配置未知权限项")
        self.assertIn("权限项", (data.get("error") or {}).get("message", ""))
        status, data = self.api(
            "admin", "PUT", "/api/users/%d/permissions" % staff_id, {"permissions": "all"}
        )
        self.assert_error(status, data, 400, None, "权限配置格式非法")

        # ---- 管理员本身不可配置权限项
        status, data = self.api(
            "admin", "PUT", "/api/users/%d/permissions" % self.uid("admin"), {"permissions": {"customer_create": False}}
        )
        self.assert_error(status, data, 400, None, "给管理员配置权限项")

        # ---- 重置密码：旧会话失效，旧密码不可登录，新密码可登录
        status, data = self.api(
            "admin", "POST", "/api/users/%d/reset-password" % staff_id, {"password": "123"}
        )
        self.assert_error(status, data, 400, None, "重置密码过短")
        status, data = self.api(
            "admin", "POST", "/api/users/%d/reset-password" % staff_id, {"password": password_b}
        )
        self.assertEqual(status, 200, "重置密码失败: %s" % data)
        status, data = self.api(username, "GET", "/api/auth/me")
        self.assert_error(status, data, 401, "unauthorized", "重置密码后旧会话应失效")
        _, status, data, _ = self.login(username, password_a)
        self.assert_error(status, data, 401, "invalid_credentials", "重置密码后旧密码应失效")
        new_client, status, data, _ = self.login(username, password_b)
        self.assertEqual(status, 200, "重置密码后新密码应可登录: %s" % data)
        self.clients[username] = new_client

        # ---- 停用账号：不可登录，现有会话失效
        status, data = self.api("admin", "PUT", "/api/users/%d" % staff_id, {"status": "disabled"})
        self.assertEqual(status, 200, "停用业务账户失败: %s" % data)
        status, data = self.api(username, "GET", "/api/auth/me")
        self.assert_error(status, data, 401, "unauthorized", "停用后现有会话应失效")
        _, status, data, _ = self.login(username, password_b)
        self.assert_error(status, data, 403, "account_disabled", "停用账号登录")

        # ---- 管理员不能降级/停用自己，系统必须保留管理员
        status, data = self.api("admin", "PUT", "/api/users/%d" % self.uid("admin"), {"role": "staff"})
        self.assert_error(status, data, 400, None, "管理员降级自己")
        status, data = self.api("admin", "PUT", "/api/users/%d" % self.uid("admin"), {"status": "disabled"})
        self.assert_error(status, data, 400, None, "管理员停用自己")

        # ---- 团队组长必须是业务账户
        status, data = self.api(
            "admin", "PUT", "/api/teams/%d" % self.team1["id"], {"leader_id": self.uid("admin")}
        )
        self.assert_error(status, data, 400, None, "把管理员设为团队组长")

        # ---- 删除业务账户：从列表消失，审计留痕
        status, data = self.api("admin", "DELETE", "/api/users/%d" % staff_id)
        self.assertEqual(status, 200, "删除业务账户失败: %s" % data)
        status, listing = self.get("admin", "/api/users", {"search": username})
        self.assertEqual(status, 200)
        self.assertNotIn(staff_id, {u["id"] for u in listing["users"]}, "删除后账号不应出现在列表")
        status, active = self.get("admin", "/api/users", {"status": "active"})
        self.assertEqual(status, 200)
        self.assertNotIn(staff_id, {u["id"] for u in active["users"]})
        status, logs = self.get("admin", "/api/logs", {"action": "update_user_permissions", "page_size": 100})
        self.assertEqual(status, 200)
        self.assertTrue(
            any(log["detail"].get("username") == username for log in logs["logs"]),
            "权限变更应写入审计日志",
        )
        status, logs = self.get("admin", "/api/logs", {"action": "reset_password", "page_size": 100})
        self.assertEqual(status, 200)
        self.assertTrue(
            any(log["detail"].get("username") == username for log in logs["logs"]),
            "重置密码应写入审计日志",
        )

        # 该账号名下客户仍保留，可由管理员回收
        status, owners = self.get("admin", "/api/customers", {"search": "QA 权限测试客户 %s" % username, "page_size": 100})
        if status == 200:
            for item in owners["customers"]:
                self.assertEqual(item["owner_id"], staff_id, "账号删除不应改变历史客户负责人")


    # ==================================================================
    # 22. 报价记录与出货记录（货代核心业务对象）
    # ==================================================================
    def test_22_quotes_and_shipments(self):
        cid = self.customer_id("Golden Gate Freight Inc.")  # sales1 负责
        self.assertEqual(self.customer_map["Golden Gate Freight Inc."]["owner_id"], self.uid("sales1"))

        # ---- 业务账户可在本人客户下新增报价
        status, created = self.api(
            "sales1",
            "POST",
            "/api/customers/%d/quotes" % cid,
            {
                "lane": "美西",
                "pol": "上海",
                "pod": "奥克兰",
                "service_mode": "整柜 FCL",
                "container_type": "40HQ",
                "carrier": "CMA CGM",
                "ocean_freight": 3280,
                "currency": "USD",
                "surcharge": "含目的港 THC",
                "transit_days": 24,
                "valid_from": self.server_today(),
                "valid_until": self.server_now().strftime("%Y-%m-%d"),
                "status": "待回复",
            },
        )
        self.assertEqual(status, 200, "业务账户新增报价失败: %s" % created)
        quote_id = created["id"]
        self.assertTrue(created["quote_no"].startswith("Q"), "应自动生成报价单号")

        # ---- 非法取值被拒绝
        status, data = self.api(
            "sales1",
            "POST",
            "/api/customers/%d/quotes" % cid,
            {"carrier": "FAKE LINE", "ocean_freight": 100},
        )
        self.assert_error(status, data, 400, None, "报价使用未知船司")
        status, data = self.api(
            "sales1",
            "POST",
            "/api/customers/%d/quotes" % cid,
            {"ocean_freight": -1},
        )
        self.assert_error(status, data, 400, None, "报价海运费为负数")
        status, data = self.api(
            "sales1",
            "POST",
            "/api/customers/%d/quotes" % cid,
            {"lane": "北极线"},
        )
        self.assert_error(status, data, 400, None, "报价使用未知航线")

        # ---- 详情页返回报价与出货统计
        status, detail = self.get("sales1", "/api/customers/%d" % cid)
        self.assertEqual(status, 200)
        self.assertIn(quote_id, {q["id"] for q in detail["quotes"]}, "详情应返回报价记录")
        self.assertGreaterEqual(detail["trade_summary"]["quote_count"], 1)
        self.assertGreaterEqual(detail["trade_summary"]["quote_pending"], 1)

        # ---- 更新报价状态为已接受
        status, data = self.api("sales1", "PUT", "/api/quotes/%d" % quote_id, {"status": "已接受"})
        self.assertEqual(status, 200, "更新报价失败: %s" % data)
        status, detail = self.get("sales1", "/api/customers/%d" % cid)
        quote = next(q for q in detail["quotes"] if q["id"] == quote_id)
        self.assertEqual(quote["status"], "已接受")
        self.assertEqual(quote["ocean_freight"], 3280.0)

        # ---- 新增出货：自动生成订舱号
        status, ship = self.api(
            "sales1",
            "POST",
            "/api/customers/%d/shipments" % cid,
            {
                "carrier": "CMA CGM",
                "vessel_voyage": "CMA CGM RIVOLI 092E",
                "pol": "上海",
                "pod": "奥克兰",
                "service_mode": "整柜 FCL",
                "container_type": "40HQ",
                "container_qty": 2,
                "etd": self.server_today(),
                "eta": self.server_now().strftime("%Y-%m-%d"),
                "status": "已订舱",
                "gp_amount": 2400,
            },
        )
        self.assertEqual(status, 200, "新增出货失败: %s" % ship)
        ship_id = ship["id"]
        self.assertTrue(ship["booking_no"].startswith("BK"), "应自动生成订舱号")
        status, data = self.api(
            "sales1",
            "POST",
            "/api/customers/%d/shipments" % cid,
            {"container_qty": 0},
        )
        self.assert_error(status, data, 400, None, "出货箱量为 0")
        status, data = self.api(
            "sales1",
            "POST",
            "/api/customers/%d/shipments" % cid,
            {"status": "已起飞"},
        )
        self.assert_error(status, data, 400, None, "出货状态非法")

        status, detail = self.get("sales1", "/api/customers/%d" % cid)
        self.assertIn(ship_id, {s["id"] for s in detail["shipments"]})
        self.assertGreaterEqual(detail["trade_summary"]["shipment_active"], 1)

        # ---- 编辑出货状态与毛利
        status, data = self.api(
            "sales1", "PUT", "/api/shipments/%d" % ship_id, {"status": "已开船", "gp_amount": 2680}
        )
        self.assertEqual(status, 200, "更新出货失败: %s" % data)
        status, detail = self.get("sales1", "/api/customers/%d" % cid)
        item = next(s for s in detail["shipments"] if s["id"] == ship_id)
        self.assertEqual(item["status"], "已开船")
        self.assertEqual(item["gp_amount"], 2680.0)

        # ---- 他人客户不可维护报价/出货
        other_cid = self.customer_id("Pioneer Auto Parts")  # sales2 负责
        status, data = self.api(
            "sales1", "POST", "/api/customers/%d/quotes" % other_cid, {"ocean_freight": 100}
        )
        self.assert_error(status, data, 403, "forbidden", "业务账户给他人客户报价")
        status, data = self.api("sales1", "PUT", "/api/quotes/%d" % quote_id, {"status": "已拒绝"})
        self.assertEqual(status, 200, "本人报价仍可更新")

        # ---- 管理员可维护任意客户报价
        status, admin_quote = self.api(
            "admin", "POST", "/api/customers/%d/quotes" % other_cid, {"ocean_freight": 3400, "carrier": "COSCO"}
        )
        self.assertEqual(status, 200, "管理员跨账号报价失败: %s" % admin_quote)
        status, data = self.api("admin", "DELETE", "/api/quotes/%d" % admin_quote["id"])
        self.assertEqual(status, 200, "管理员删除报价失败: %s" % data)
        status, detail = self.get("admin", "/api/customers/%d" % other_cid)
        self.assertNotIn(admin_quote["id"], {q["id"] for q in detail["quotes"]}, "删除后不应出现在详情")

        # ---- 缺少「编辑客户」权限时不可维护报价
        username = "qa_trade_%d" % int(time.time())
        status, account = self.api(
            "admin",
            "POST",
            "/api/users",
            {
                "username": username,
                "name": "QA 报价权限账户",
                "role": "staff",
                "password": "QaStaff@123",
                "team_id": self.team1["id"],
            },
        )
        self.assertEqual(status, 200, "创建权限测试账户失败: %s" % account)
        trade_uid = account["id"]
        perm_keys = [
            "customer_create", "customer_edit", "customer_delete", "customer_followup",
            "customer_import", "customer_export", "task_manage", "report_view",
        ]
        self.api("admin", "PUT", "/api/users/%d/permissions" % trade_uid,
                 {"permissions": {k: False for k in perm_keys}})
        status, owned = self.post_customer(
            "admin", {"company_name": "QA 报价权限客户 %d" % int(time.time()), "customer_type": "直客", "owner_id": trade_uid}
        )
        self.assertEqual(status, 200, "创建权限测试客户失败: %s" % owned)
        client, status, data, _ = self.login(username, "QaStaff@123")
        self.assertEqual(status, 200)
        self.clients[username] = client
        status, data = self.api(username, "POST", "/api/customers/%d/quotes" % owned["id"], {"ocean_freight": 100})
        self.assert_error(status, data, 403, "permission_denied", "无编辑权限时新增报价")
        status, data = self.api(username, "DELETE", "/api/quotes/%d" % quote_id)
        self.assert_error(status, data, 403, "forbidden", "无权限账户删除他人报价")

        # ---- 审计日志记录报价/出货动作
        status, logs = self.get("admin", "/api/logs", {"action": "create_quote", "page_size": 100})
        self.assertEqual(status, 200)
        self.assertTrue(any(log["entity_id"] == cid for log in logs["logs"]), "新增报价应写审计日志")
        status, logs = self.get("admin", "/api/logs", {"action": "create_shipment", "page_size": 100})
        self.assertTrue(any(log["entity_id"] == cid for log in logs["logs"]), "新增出货应写审计日志")

    # ==================================================================
    # 23. 两类客户性质 / 合作状态 / 客户画像 / 开发过程记录（v3.0.0）
    # ==================================================================
    def test_23_two_types_cooperation_profile_and_dev_records(self):
        # ---- 客户性质只有「直客 / 同行」两类
        status, meta = self.get("admin", "/api/meta")
        self.assertEqual(status, 200)
        self.assertEqual(meta["customer_types"], ["直客", "同行"], "客户性质只保留两类")
        self.assertEqual(meta["cooperation_statuses"], ["未合作", "已合作"])
        self.assertEqual(len(meta["stages"]), 10, "未合作 6 阶段 + 已合作 4 阶段")
        self.assertIn("直客", meta["profile_fields"])
        self.assertIn("同行", meta["profile_fields"])
        self.assertNotEqual(
            [f["key"] for f in meta["profile_fields"]["直客"]],
            [f["key"] for f in meta["profile_fields"]["同行"]],
            "直客与同行的客户画像字段必须不同",
        )
        self.assertEqual(
            [f["label"] for f in meta["profile_fields"]["直客"]],
            ["主做平台", "主营产品", "主要出口国家", "出货量", "出货频率",
             "决策人描述", "现合作货代", "主要特点"],
            "直客画像字段与业务口径一致",
        )
        self.assertEqual(
            [f["label"] for f in meta["profile_fields"]["同行"]],
            ["主做线路", "货物类型", "合作模式", "月出货量", "决策人描述",
             "合作货代", "合作风险点"],
            "同行画像字段与业务口径一致",
        )
        self.assertEqual(meta["profile_custom"]["key"], "custom")
        self.assertGreaterEqual(meta["profile_custom"]["limit"], 10, "自定义描述要有足够的条数上限")
        source_names = [item["name"] for item in meta["sources"]]
        self.assertIn("电话开发", source_names, "客户来源应包含电话开发")
        self.assertIn("线下陌拜", source_names, "客户来源应包含线下陌拜")

        # ---- 取消主营航线 / 服务方式 / 箱型：接口不再读写这些字段
        status, data = self.post_customer(
            "admin",
            {"company_name": "QA 三类字段客户 %d" % int(time.time()), "customer_type": "直客",
             "lane": "美西", "service_mode": "整柜 FCL", "container_types": "40HQ"},
        )
        self.assertEqual(status, 200, "创建客户失败: %s" % data)
        cid = data["id"]
        status, detail = self.get("admin", "/api/customers/%d" % cid)
        self.assertEqual(status, 200)
        for removed in ("lane", "pol", "pod", "service_mode", "container_types"):
            self.assertNotIn(removed, detail["customer"], f"客户档案不应再返回 {removed}")

        # ---- 旧的六类性质被拒绝
        status, data = self.post_customer(
            "admin", {"company_name": "QA 非法性质客户", "customer_type": "海外代理"}
        )
        self.assert_error(status, data, 400, None, "非法客户性质")
        self.assertIn("客户性质", data["error"]["message"])

        # ---- 合作状态与阶段必须匹配
        status, data = self.post_customer(
            "admin",
            {"company_name": "QA 状态冲突客户", "customer_type": "同行",
             "cooperation_status": "已合作", "stage": "待联系"},
        )
        self.assert_error(status, data, 400, None, "已合作 + 待联系")
        self.assertIn("已合作", data["error"]["message"])

        # ---- 已合作客户：阶段、健康度、画像（同行分支）
        status, data = self.post_customer(
            "admin",
            {"company_name": "QA 已合作同行", "customer_type": "同行",
             "cooperation_status": "已合作", "stage": "稳定合作", "coop_health": "预警",
             "source": "线下陌拜",
             "profile": {"main_routes": "美西整柜", "cargo_types": "普货、家具",
                         "coop_model": "订舱代理", "monthly_volume": "40 TEU/月",
                         "decision_desc": "老板定价，操作主管对接",
                         "coop_forwarder": "MATSON 合约舱位", "risk": "账期偏长",
                         "platform": "亚马逊",
                         "custom": [{"label": "返点", "value": "月度 1%"},
                                    {"label": "旺季", "value": "9-11 月舱位紧张"}]}},
        )
        self.assertEqual(status, 200, "创建已合作同行失败: %s" % data)
        peer_id = data["id"]
        status, detail = self.get("admin", "/api/customers/%d" % peer_id)
        peer = detail["customer"]
        self.assertEqual(peer["cooperation_status"], "已合作")
        self.assertEqual(peer["coop_health"], "预警")
        self.assertTrue(peer["cooperating"])
        self.assertEqual(peer["follow_mode"], "合作")
        self.assertEqual(peer["profile"]["main_routes"], "美西整柜")
        self.assertEqual(peer["profile"]["coop_model"], "订舱代理")
        self.assertNotIn("platform", peer["profile"], "同行画像不接受直客字段")
        self.assertEqual(len(peer["profile"]["custom"]), 2, "自定义描述应完整保存")
        self.assertEqual(peer["profile"]["custom"][0], {"label": "返点", "value": "月度 1%"})

        # ---- 未合作客户：健康度被清空，画像走直客分支
        status, data = self.post_customer(
            "admin",
            {"company_name": "QA 未合作直客", "customer_type": "直客", "coop_health": "预警",
             "profile": {"platform": "亚马逊 + 独立站", "product": "小家电",
                         "export_countries": "美国、加拿大", "shipment_volume": "12 TEU/月",
                         "ship_freq": "每周", "decision_desc": "老板拍板，要求当天回复",
                         "current_forwarder": "现用一家宁波货代", "feature": "旺季爆单",
                         "main_routes": "美西整柜"}},
        )
        self.assertEqual(status, 200, "创建未合作直客失败: %s" % data)
        direct_id = data["id"]
        status, detail = self.get("admin", "/api/customers/%d" % direct_id)
        direct = detail["customer"]
        self.assertEqual(direct["cooperation_status"], "未合作")
        self.assertEqual(direct["coop_health"], "", "未合作客户不保留合作健康度")
        self.assertEqual(direct["follow_mode"], "开发")
        self.assertEqual(direct["profile"]["platform"], "亚马逊 + 独立站")
        self.assertEqual(direct["profile"]["export_countries"], "美国、加拿大")
        self.assertNotIn("main_routes", direct["profile"], "直客画像不接受同行字段")

        # ---- 画像枚举校验：出货频率不在取值表内 → 400
        status, data = self.post_customer(
            "admin",
            {"company_name": "QA 非法画像客户", "customer_type": "直客",
             "profile": {"ship_freq": "每小时"}},
        )
        self.assert_error(status, data, 400, None, "非法画像取值")

        # ---- 自定义描述：占用核心字段名 / 超长 都要拦下来
        status, data = self.post_customer(
            "admin",
            {"company_name": "QA 自定义占用内置字段", "customer_type": "直客",
             "profile": {"custom": [{"label": "主营产品", "value": "重复了"}]}},
        )
        self.assert_error(status, data, 400, None, "自定义描述占用内置字段名")
        status, data = self.post_customer(
            "admin",
            {"company_name": "QA 自定义超长", "customer_type": "直客",
             "profile": {"custom": [{"label": "很长的描述项名称超过二十个字限制的测试用例", "value": "x"}]}},
        )
        self.assert_error(status, data, 400, None, "自定义描述名称超长")

        # ---- 自定义描述可增删：更新时只保留提交的内容
        status, detail = self.get("admin", "/api/customers/%d" % peer_id)
        keep = dict(detail["customer"]["profile"])
        keep["custom"] = [{"label": "返点", "value": "月度 1.5%"}]
        status, data = self.api("admin", "PUT", "/api/customers/%d" % peer_id, {"profile": keep})
        self.assertEqual(status, 200, "更新自定义描述失败: %s" % data)
        status, detail = self.get("admin", "/api/customers/%d" % peer_id)
        self.assertEqual(detail["customer"]["profile"]["custom"],
                         [{"label": "返点", "value": "月度 1.5%"}], "自定义描述应被覆盖为新内容")

        # ---- 开发过程记录：未合作客户默认记「开发」
        status, record = self.api(
            "admin",
            "POST",
            "/api/customers/%d/followups" % direct_id,
            {"method": "陌拜", "content": "上门陌拜，前台转接物流经理",
             "feedback": "客户现用两家货代", "result": "已接通待跟进",
             "objection": "嫌报价高 40 美元/柜", "next_plan": "下周寄送案例",
             "next_follow_at": self.server_now().strftime("%Y-%m-%d") + " 10:00:00"},
        )
        self.assertEqual(status, 200, "新增开发过程记录失败: %s" % record)
        self.assertEqual(record["kind"], "开发")
        self.assertIn("开发过程", record["message"])

        # 未合作客户不能记合作情况，已合作客户不能记开发过程
        status, data = self.api(
            "admin", "POST", "/api/customers/%d/followups" % direct_id,
            {"method": "电话", "content": "x", "kind": "合作"},
        )
        self.assert_error(status, data, 400, None, "未合作客户记合作情况")
        status, data = self.api(
            "admin", "POST", "/api/customers/%d/followups" % peer_id,
            {"method": "电话", "content": "x", "kind": "开发"},
        )
        self.assert_error(status, data, 400, None, "已合作客户记开发过程")

        # ---- 合作情况记录：卡点/异议落库
        status, record = self.api(
            "admin", "POST", "/api/customers/%d/followups" % peer_id,
            {"method": "拜访", "content": "月度复盘，核对本月出货",
             "result": "正常出货", "objection": "派送预约被取消一次",
             "next_plan": "优化目的港派送流程"},
        )
        self.assertEqual(status, 200, "新增合作情况记录失败: %s" % record)
        self.assertEqual(record["kind"], "合作")

        # ---- 详情里的记录汇总
        status, detail = self.get("admin", "/api/customers/%d" % peer_id)
        self.assertEqual(detail["record_summary"]["coop_count"], 1)
        self.assertEqual(detail["record_summary"]["dev_count"], 0)
        status, detail = self.get("admin", "/api/customers/%d" % direct_id)
        self.assertEqual(detail["record_summary"]["dev_count"], 1)
        self.assertEqual(detail["record_summary"]["objection_count"], 1)

        # ---- 阶段变更自动同步合作状态
        status, data = self.api("admin", "POST", "/api/customers/%d/stage" % direct_id,
                                {"stage": "稳定合作"})
        self.assertEqual(status, 200, "阶段变更失败: %s" % data)
        self.assertEqual(data["cooperation_status"], "已合作", "推进到稳定合作应自动变为已合作")
        status, detail = self.get("admin", "/api/customers/%d" % direct_id)
        self.assertEqual(detail["customer"]["cooperation_status"], "已合作")
        self.assertEqual(detail["customer"]["coop_health"], "正常")
        status, logs = self.get("admin", "/api/logs", {"action": "cooperation_status_change", "page_size": 100})
        self.assertEqual(status, 200)
        self.assertTrue(any(log["entity_id"] == direct_id for log in logs["logs"]),
                        "合作状态变化应写审计日志")

        # ---- 列表筛选：合作状态 / 客户性质
        status, listing = self.get("admin", "/api/customers",
                                   {"cooperation_status": "已合作", "page_size": 100})
        self.assertEqual(status, 200)
        self.assertTrue(all(c["cooperation_status"] == "已合作" for c in listing["customers"]))
        self.assertEqual(listing["summary"]["cooperating"],
                         listing["pagination"]["total"])
        status, listing = self.get("admin", "/api/customers",
                                   {"customer_type": "同行", "page_size": 100})
        self.assertEqual(status, 200)
        self.assertTrue(all(c["customer_type"] == "同行" for c in listing["customers"]))
        self.assertEqual(
            listing["summary"]["peer"] + listing["summary"]["direct"],
            listing["summary"]["total"],
            "客户性质只有两类，同行 + 直客 = 总数",
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
