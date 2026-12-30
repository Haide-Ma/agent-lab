"""Threaded HTTP server, JSON API and static workbench for the V0.3.1 MVP."""

from __future__ import annotations

import argparse
import ipaddress
import json
import math
import mimetypes
import sys
import traceback
from http import HTTPStatus
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote

from . import resource_root, version
from .auth import SESSION_COOKIE, AuthManager, generate_token
from .db import utcnow
from .service import PlatformService, ServiceError


WEB_ROOT = resource_root() / "web"
ASSETS_ROOT = resource_root() / "assets"
MAX_BODY_BYTES = 2 * 1024 * 1024
PUBLIC_STATIC = {"/static/styles.css", "/static/login.js"}


def is_loopback_host(host: str) -> bool:
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


class PlatformHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        server_address: tuple[str, int],
        service: PlatformService,
        auth_manager: AuthManager | None = None,
    ):
        super().__init__(server_address, PlatformHandler)
        self.service = service
        self.auth_manager = auth_manager


class PlatformHandler(BaseHTTPRequestHandler):
    server_version = f"DesignPlatform/{version()}"

    @property
    def svc(self) -> PlatformService:
        return self.server.service  # type: ignore[attr-defined]

    @property
    def auth(self) -> AuthManager | None:
        return self.server.auth_manager  # type: ignore[attr-defined]

    # ------------------------------------------------------------------
    # response helpers
    # ------------------------------------------------------------------
    def _headers(
        self,
        status: int,
        content_type: str,
        length: int,
        extra: dict[str, str] | None = None,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(length))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
            "script-src 'self'; connect-src 'self'; font-src 'self'; base-uri 'none'; "
            "form-action 'self'; frame-ancestors 'none'",
        )
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()

    def _json(
        self, status: int, payload: Any, extra: dict[str, str] | None = None
    ) -> None:
        content = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._headers(status, "application/json; charset=utf-8", len(content), extra)
        if self.command != "HEAD":
            self.wfile.write(content)

    def _ok(
        self, payload: Any, status: int = 200, extra: dict[str, str] | None = None
    ) -> None:
        self._json(status, payload, extra)

    def _error(
        self,
        status: int,
        message: str,
        code: str,
        extra: dict[str, str] | None = None,
    ) -> None:
        self._json(status, {"error": message, "code": code}, extra)

    def _redirect(self, location: str) -> None:
        self._headers(302, "text/plain; charset=utf-8", 0, {"Location": location})

    def _body(self) -> dict[str, Any]:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError as exc:
            raise ServiceError("Content-Length 无效。", "bad_request", 400) from exc
        if length > MAX_BODY_BYTES:
            raise ServiceError("请求体过大。", "payload_too_large", 413)
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        try:
            value = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ServiceError("请求体不是合法 UTF-8 JSON。", "bad_json", 400) from exc
        if not isinstance(value, dict):
            raise ServiceError("请求体必须是 JSON 对象。", "bad_json", 400)
        return value

    def _actor(self) -> str | None:
        return self.headers.get("X-Actor-Id")

    def _file(
        self,
        file_path: Path,
        download_name: str | None = None,
        media_type: str | None = None,
    ) -> None:
        if not file_path.exists() or not file_path.is_file():
            self._error(HTTPStatus.NOT_FOUND, "文件不存在。", "not_found")
            return
        content = file_path.read_bytes()
        mime = (
            media_type
            or mimetypes.guess_type(str(file_path))[0]
            or "application/octet-stream"
        )
        if mime.startswith("text/") and "charset" not in mime:
            mime += "; charset=utf-8"
        extra: dict[str, str] = {}
        if download_name:
            ascii_fallback = download_name.encode("ascii", "ignore").decode("ascii") or "artifact"
            extra["Content-Disposition"] = (
                f"attachment; filename=\"{ascii_fallback.replace(chr(34), '')}\"; "
                f"filename*=UTF-8''{quote(download_name)}"
            )
        self._headers(200, mime, len(content), extra)
        if self.command != "HEAD":
            self.wfile.write(content)

    # ------------------------------------------------------------------
    # authentication helpers
    # ------------------------------------------------------------------
    def _session_cookie(self) -> str | None:
        header = self.headers.get("Cookie")
        if not header:
            return None
        try:
            cookies = SimpleCookie()
            cookies.load(header)
        except CookieError:
            return None
        morsel = cookies.get(SESSION_COOKIE)
        return morsel.value if morsel else None

    def _is_authenticated(self) -> bool:
        auth = self.auth
        return auth is None or auth.verify_session(self._session_cookie())

    def _cookie_header(self, value: str, max_age: int) -> str:
        parts = [
            f"{SESSION_COOKIE}={value}",
            "Path=/",
            "HttpOnly",
            "SameSite=Lax",
            f"Max-Age={max_age}",
        ]
        forwarded_proto = (self.headers.get("X-Forwarded-Proto") or "").split(",")[0]
        if forwarded_proto.strip().lower() == "https":
            parts.append("Secure")
        return "; ".join(parts)

    def _login(self) -> None:
        auth = self.auth
        if auth is None:
            self._error(400, "当前未启用访问口令。", "auth_not_required")
            return
        retry_after = auth.login_retry_after()
        if retry_after > 0:
            self._error(
                429,
                "口令尝试次数过多，请稍后再试。",
                "too_many_attempts",
                {"Retry-After": str(max(1, math.ceil(retry_after)))},
            )
            return
        body = self._body()
        if not auth.verify_token(body.get("token")):
            auth.record_login_failure()
            self._error(401, "访问口令不正确。", "invalid_token")
            return
        auth.record_login_success()
        session = auth.issue_session()
        self._ok(
            {"ok": True, "version": version()},
            extra={"Set-Cookie": self._cookie_header(session, auth.ttl_seconds)},
        )

    def _logout(self) -> None:
        auth = self.auth
        if auth is not None:
            auth.revoke_session(self._session_cookie())
        self._ok(
            {"ok": True},
            extra={"Set-Cookie": self._cookie_header("", 0)},
        )

    # ------------------------------------------------------------------
    # routing
    # ------------------------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802
        try:
            path = unquote(self.path.split("?", 1)[0])
            if path == "/api/health":
                self._ok(
                    {
                        "ok": True,
                        "version": version(),
                        "time": utcnow(),
                        "auth_required": self.auth is not None,
                    }
                )
                return
            if path == "/favicon.ico":
                icon = ASSETS_ROOT / "platform.ico"
                if icon.is_file():
                    self._file(icon, media_type="image/x-icon")
                else:
                    self._headers(204, "image/x-icon", 0)
                return
            if path == "/login":
                if self._is_authenticated():
                    self._redirect("/")
                else:
                    self._file(WEB_ROOT / "login.html")
                return
            if path in PUBLIC_STATIC:
                self._file(WEB_ROOT / path[len("/static/"):])
                return
            if self.auth is not None and not self._is_authenticated():
                if path.startswith("/api/"):
                    self._error(401, "需要访问口令。请先登录。", "auth_required")
                elif path.startswith("/static/"):
                    self._error(401, "需要访问口令。请先登录。", "auth_required")
                else:
                    self._redirect("/login")
                return
            if path == "/api/meta":
                payload = self.svc.get_meta()
                payload["auth_required"] = self.auth is not None
                self._ok(payload)
                return
            if path == "/api/standards":
                self._ok({"standards": self.svc.list_standards()})
                return
            if path == "/api/projects":
                self._ok({"projects": self.svc.list_projects()})
                return
            parts = [part for part in path.split("/") if part]
            if len(parts) == 3 and parts[:2] == ["api", "projects"]:
                self._ok(self.svc.get_project(parts[2]))
                return
            if len(parts) == 4 and parts[:2] == ["api", "artifacts"] and parts[3] == "download":
                art = self.svc.artifact_download(parts[2])
                self._file(Path(art["path"]), art["file_name"], art["media_type"])
                return
            if path.startswith("/api/"):
                self._error(404, "接口不存在。", "not_found")
                return
            self._serve_static(path)
        except ServiceError as exc:
            self._error(exc.http_status, exc.message, exc.code)
        except BrokenPipeError:
            pass
        except Exception:
            self._log_exception()
            self._error(500, "服务器内部错误，请查看运行日志。", "internal_error")

    def do_HEAD(self) -> None:  # noqa: N802
        self.do_GET()

    def do_POST(self) -> None:  # noqa: N802
        try:
            path = unquote(self.path.split("?", 1)[0])
            if path == "/api/login":
                self._login()
                return
            if path == "/api/logout":
                self._logout()
                return
            if self.auth is not None and not self._is_authenticated():
                self._error(401, "需要访问口令。请先登录。", "auth_required")
                return
            body = self._body()
            actor = self._actor()
            parts = [part for part in path.split("/") if part]
            if path == "/api/projects":
                self._ok(self.svc.create_project(actor, body), 201)
                return
            if path == "/api/standards":
                self._ok(self.svc.create_standard(actor, body), 201)
                return
            if len(parts) == 4 and parts[:2] == ["api", "standards"] and parts[3] == "publish":
                self._ok(self.svc.publish_standard(parts[2], actor))
                return
            if len(parts) == 4 and parts[:2] == ["api", "projects"] and parts[3] == "start":
                self._ok(self.svc.start_project(parts[2], actor))
                return
            if (
                len(parts) == 6
                and parts[:2] == ["api", "projects"]
                and parts[3] == "gates"
                and parts[5] == "decision"
            ):
                self._ok(
                    self.svc.decide_gate(
                        parts[2],
                        parts[4],
                        actor,
                        str(body.get("decision") or ""),
                        str(body.get("comment") or ""),
                        str(body["target_step"]) if body.get("target_step") else None,
                    )
                )
                return
            if (
                len(parts) == 6
                and parts[:2] == ["api", "projects"]
                and parts[3] == "steps"
                and parts[5] == "regenerate"
            ):
                self._ok(self.svc.regenerate_step(parts[2], parts[4], actor))
                return
            self._error(404, "接口不存在。", "not_found")
        except ServiceError as exc:
            self._error(exc.http_status, exc.message, exc.code)
        except BrokenPipeError:
            pass
        except Exception:
            self._log_exception()
            self._error(500, "服务器内部错误，请查看运行日志。", "internal_error")

    def _serve_static(self, path: str) -> None:
        if path in ("/", "/index.html"):
            target = WEB_ROOT / "index.html"
        elif path.startswith("/static/"):
            candidate = (WEB_ROOT / path[len("/static/"):]).resolve()
            try:
                candidate.relative_to(WEB_ROOT.resolve())
            except ValueError:
                self._error(403, "路径越界。", "forbidden")
                return
            target = candidate
        else:
            self._error(404, "页面不存在。", "not_found")
            return
        self._file(target)

    def _log_exception(self) -> None:
        if sys.stderr is not None:
            traceback.print_exc(file=sys.stderr)

    def log_message(self, fmt: str, *args: Any) -> None:
        if self.path.startswith("/api/") and sys.stderr is not None:
            sys.stderr.write("[api] %s %s\n" % (self.address_string(), fmt % args))


def create_server(
    service: PlatformService,
    host: str = "127.0.0.1",
    port: int = 8765,
    *,
    auth_required: bool = False,
    access_token: str | None = None,
    auth_manager: AuthManager | None = None,
) -> PlatformHTTPServer:
    """Create a server; supplying a token or auth manager always enables auth."""
    if auth_manager is not None:
        auth_required = True
    elif auth_required or access_token is not None:
        if not access_token:
            raise ValueError("启用访问口令时必须提供口令。")
        auth_manager = AuthManager(access_token)
        auth_required = True
    return PlatformHTTPServer(
        (host, port),
        service,
        auth_manager if auth_required else None,
    )


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=f"设计生产智能体平台 V{version()} 本地/内网 MVP")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--data-dir", default=None)
    parser.add_argument(
        "--auth-token",
        default=None,
        help="访问口令（至少 8 个有效字符）。绑定非本机地址时未提供则自动生成。",
    )
    args = parser.parse_args(argv)
    auth_required = args.auth_token is not None or not is_loopback_host(args.host)
    token = args.auth_token
    if auth_required and not token:
        token = generate_token()
    service = PlatformService(args.data_dir)
    try:
        server = create_server(
            service,
            args.host,
            args.port,
            auth_required=auth_required,
            access_token=token,
        )
    except (OSError, ValueError) as exc:
        print(f"启动失败：{exc}", file=sys.stderr)
        raise SystemExit(1) from exc
    host, port = server.server_address[:2]
    display_host = "127.0.0.1" if host in ("0.0.0.0", "") else host
    print(f"设计生产智能体平台 V{version()} 本地/内网 MVP")
    print(f"打开： http://{display_host}:{port}")
    if auth_required:
        print(f"访问口令： {token}")
        print("已启用访问口令。HTTP 只适合受信任内网；外网请经 VPN 或 HTTPS 反向代理访问。")
    else:
        print("本机模式：仅监听回环地址，不需要访问口令。")
    print(f"数据目录： {service.data_dir}")
    print("提示：这是演示适配器版本，真实模型/CAD 接入尚未实现。按 Ctrl+C 停止。")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止。")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
