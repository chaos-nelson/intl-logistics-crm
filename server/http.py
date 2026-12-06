"""HTTP server, request context, authentication gate and static file serving."""
from __future__ import annotations

import json
import mimetypes
import os
import re
import sys
import traceback
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from . import api  # noqa: F401  (imports register API routes)
from .config import (
    ADMIN_PASSWORD,
    ADMIN_PASSWORD_IS_GENERATED,
    ADMIN_USERNAME,
    APP_NAME,
    APP_VERSION,
    HOST,
    MAX_JSON_BODY,
    PORT,
    SECURE_COOKIE,
    SEED_DEMO,
    SESSION_COOKIE,
    SESSION_TTL_DAYS,
    STATIC_DIR,
)
from .database import connect, init_database
from .security import hash_token
from .permissions import Principal
from .routing import ROUTES, Response, find_route
from .utils import ApiError

MUTATING = {"POST", "PUT", "PATCH", "DELETE"}


class RequestContext:
    def __init__(self, handler, match_args, route_item):
        self.handler = handler
        self.method = handler.command
        parsed = urlparse(handler.path)
        self.path = parsed.path
        self.query = {k: v[0] for k, v in parse_qs(parsed.query, keep_blank_values=True).items()}
        self.match_args = match_args
        self.route_item = route_item
        self.conn = connect()
        self.user: Principal | None = None
        self.body = None
        self.ip = handler.client_address[0] if handler.client_address else ""
        self.response_headers: dict[str, str] = {}
        self._cookie: str | None = None

    def set_cookie(self, value: str, max_age: int):
        cookie = f"{SESSION_COOKIE}={value}; Path=/; HttpOnly; SameSite=Lax; Max-Age={max_age}"
        if SECURE_COOKIE:
            cookie += "; Secure"
        self.response_headers["Set-Cookie"] = cookie

    def clear_cookie(self):
        self.response_headers["Set-Cookie"] = (
            f"{SESSION_COOKIE}=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0"
            + ("; Secure" if SECURE_COOKIE else "")
        )

    def json_body(self):
        if self.body is not None:
            return self.body
        length = int(self.handler.headers.get("Content-Length") or 0)
        if length <= 0:
            self.body = {}
            return self.body
        if length > MAX_JSON_BODY:
            raise ApiError("请求内容过大，请压缩后重试", 413, "payload_too_large")
        raw = self.handler.rfile.read(length)
        try:
            self.body = json.loads(raw.decode("utf-8")) if raw else {}
        except Exception:
            raise ApiError("请求数据不是合法的 JSON", 400, "invalid_json")
        if not isinstance(self.body, dict):
            raise ApiError("请求数据格式不正确", 400, "invalid_json")
        return self.body


class CRMHandler(BaseHTTPRequestHandler):
    server_version = "InternationalLogisticsCRM/1.0"
    protocol_version = "HTTP/1.1"

    # ---------- HTTP verbs ----------
    def do_GET(self):
        self._dispatch("GET")

    def do_POST(self):
        self._dispatch("POST")

    def do_PUT(self):
        self._dispatch("PUT")

    def do_PATCH(self):
        self._dispatch("PATCH")

    def do_DELETE(self):
        self._dispatch("DELETE")

    def do_OPTIONS(self):
        self._send(Response(body=None, status=204))

    # ---------- helpers ----------
    def log_message(self, fmt, *args):
        if os.environ.get("CRM_HTTP_LOG") == "1":
            sys.stderr.write("[http] %s - %s\n" % (self.address_string(), fmt % args))

    def _error(self, status: int, message: str, code: str = "error", details=None):
        body = {"ok": False, "error": {"message": message, "code": code}}
        if details is not None:
            body["error"]["details"] = details
        return self._send(Response(body=body, status=status))

    def _dispatch(self, method: str):
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        if path.startswith("/api/"):
            self._handle_api(method, path)
        elif method == "GET":
            self._serve_static(path)
        else:
            self._error(405, "不支持的请求方法", "method_not_allowed")

    # ---------- API ----------
    def _handle_api(self, method: str, path: str):
        route_item, match_args = find_route(method, path)
        if route_item == "method_not_allowed":
            self._error(405, f"接口不支持 {method} 方法", "method_not_allowed")
            return
        if route_item is None:
            self._error(404, "接口不存在", "not_found")
            return
        ctx = None
        try:
            ctx = RequestContext(self, match_args, route_item)
            # Same-origin guard for state changing requests (CSRF hardening).
            if method in MUTATING:
                origin = self.headers.get("Origin")
                if origin:
                    host = self.headers.get("Host", "")
                    origin_host = urlparse(origin).netloc
                    if origin_host and origin_host != host:
                        raise ApiError("跨站请求已被拒绝", 403, "csrf")
            # Always drain a mutating request body, even when the handler does
            # not need it.  Otherwise leftover JSON would corrupt the next
            # request on the same HTTP/1.1 keep-alive connection.
            if method in MUTATING:
                ctx.json_body()
            if not route_item["public"]:
                self._authenticate(ctx)
                roles = route_item.get("roles")
                if roles and ctx.user.role not in roles:
                    raise ApiError("无权执行此操作", 403, "forbidden")
            result = route_item["fn"](ctx, **match_args)
            if isinstance(result, Response):
                response = result
            elif isinstance(result, tuple) and len(result) == 2 and isinstance(result[1], int):
                response = Response(body=result[0], status=result[1])
            else:
                response = Response(body=result)
            if response.status < 400:
                ctx.conn.commit()
            else:
                ctx.conn.rollback()
            response.headers.update(ctx.response_headers)
            self._send(response)
        except ApiError as exc:
            try:
                if ctx:
                    ctx.conn.rollback()
            except Exception:
                pass
            self._error(exc.status, exc.message, exc.code, exc.details)
        except BrokenPipeError:
            pass
        except Exception as exc:
            try:
                if ctx:
                    ctx.conn.rollback()
            except Exception:
                pass
            traceback.print_exc()
            self._error(500, "服务器处理请求时发生错误", "internal_error")
        finally:
            if ctx:
                try:
                    ctx.conn.close()
                except Exception:
                    pass

    def _authenticate(self, ctx: RequestContext):
        cookie_header = self.headers.get("Cookie", "")
        token = None
        for part in cookie_header.split(";"):
            name, _, value = part.strip().partition("=")
            if name == SESSION_COOKIE:
                token = value
                break
        if not token:
            raise ApiError("请先登录", 401, "unauthorized")
        row = ctx.conn.execute(
            """SELECT u.*, t.name AS team_name, s.expires_at
               FROM sessions s JOIN users u ON u.id=s.user_id
               LEFT JOIN teams t ON t.id=u.team_id
               WHERE s.token_hash=?""",
            (hash_token(token),),
        ).fetchone()
        if not row:
            raise ApiError("登录状态已失效，请重新登录", 401, "unauthorized")
        from .config import now

        if row["expires_at"] < now().strftime("%Y-%m-%d %H:%M:%S"):
            ctx.conn.execute("DELETE FROM sessions WHERE token_hash=?", (hash_token(token),))
            raise ApiError("登录已过期，请重新登录", 401, "unauthorized")
        if row["status"] != "active" or row["deleted_at"]:
            raise ApiError("账号已停用，请联系管理员", 403, "account_disabled")
        ctx.user = Principal(row)
        ctx.token = token

    # ---------- static ----------
    def _serve_static(self, path: str):
        if path in ("/", "/index.html"):
            target = STATIC_DIR / "index.html"
        elif path == "/favicon.ico":
            self._send(Response(raw=b"", status=204))
            return
        elif path.startswith("/static/"):
            relative = path[len("/static/"):]
            target = (STATIC_DIR / relative).resolve()
            try:
                target.relative_to(STATIC_DIR.resolve())
            except ValueError:
                self._error(404, "文件不存在", "not_found")
                return
        else:
            self._error(404, "页面不存在", "not_found")
            return
        if not target.is_file():
            self._error(404, "文件不存在", "not_found")
            return
        content_type, _ = mimetypes.guess_type(str(target))
        if target.suffix == ".js":
            content_type = "application/javascript; charset=utf-8"
        elif target.suffix == ".css":
            content_type = "text/css; charset=utf-8"
        elif target.suffix == ".html":
            content_type = "text/html; charset=utf-8"
        elif target.suffix in (".svg",):
            content_type = "image/svg+xml"
        elif not content_type:
            content_type = "application/octet-stream"
        data = target.read_bytes()
        headers = {
            "Cache-Control": "no-cache" if os.environ.get("CRM_DEV") == "1" else "public, max-age=60",
            "Content-Type": content_type,
        }
        self._send(Response(raw=data, status=200, headers=headers))

    # ---------- response ----------
    def _send(self, response: Response):
        body = response.raw
        content_type = response.content_type
        if body is None:
            if response.status == 204:
                body = b""
            else:
                payload = response.body if response.body is not None else {"ok": True}
                body = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
                content_type = content_type or "application/json; charset=utf-8"
        self.send_response(response.status)
        headers = {
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "SAMEORIGIN",
            "Referrer-Policy": "same-origin",
            "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; connect-src 'self'",
        }
        headers.update(response.headers or {})
        if content_type:
            headers["Content-Type"] = content_type
        headers["Content-Length"] = str(len(body))
        if not headers.get("Cache-Control") and self.path.startswith("/api/"):
            headers["Cache-Control"] = "no-store"
        for key, value in headers.items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass


class CRMHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def run(host: str = HOST, port: int = PORT, reset: bool = False):
    init_database(reset=reset)
    server = CRMHTTPServer((host, port), CRMHandler)
    print(f"\n  {APP_NAME} v{APP_VERSION}")
    print(f"  服务已启动: http://{host}:{port}")
    if SEED_DEMO:
        print(f"  演示管理员: {ADMIN_USERNAME} / {ADMIN_PASSWORD}")
    elif ADMIN_PASSWORD_IS_GENERATED:
        print("  " + "=" * 56)
        print("  首次启动，已为管理员生成一次性口令（只显示这一次）：")
        print(f"    {ADMIN_USERNAME} / {ADMIN_PASSWORD}")
        print("  登录后请立刻修改密码；下次启动请用 CRM_ADMIN_PASSWORD 指定。")
        print("  " + "=" * 56)
    print("  按 Ctrl+C 停止服务\n")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n服务已停止")
    finally:
        server.server_close()
