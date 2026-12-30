"""Desktop launcher helpers: paths, tokens, binding rules and server runtime.

This module intentionally does not import tkinter, so ``--headless`` can run
without loading the GUI toolkit. The window lives in ``platform_app.gui``.
"""

from __future__ import annotations

import ctypes
import ipaddress
import os
import socket
import sys
import threading
from pathlib import Path

from .auth import TOKEN_MIN_LENGTH, AuthManager, generate_token, normalize_token
from .server import create_server, is_loopback_host
from .service import PlatformService


APP_NAME = "设计生产智能体平台"
LAUNCHER_TITLE = "设计生产智能体平台 · 桌面启动器"
APP_DIRNAME = "DesignProductionPlatform"
DEFAULT_DESKTOP_PORT = 8765
DEFAULT_LAN_PORT = 8766
MIN_PORT = 1024
MAX_PORT = 65535
VALID_MODES = ("desktop", "lan")
_LAUNCHER_MUTEX: int | None = None


def project_root() -> Path:
    return Path(__file__).resolve().parent.parent


def app_home() -> Path:
    """Per-user folder for the saved access token and launcher logs."""
    override = os.environ.get("PLATFORM_APP_HOME")
    if override:
        return Path(override).expanduser()
    if os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        return Path(os.environ["LOCALAPPDATA"]) / APP_DIRNAME
    return Path.home() / ".design_production_platform"


def default_data_dir() -> Path:
    override = os.environ.get("PLATFORM_DATA_DIR")
    if override:
        return Path(override).expanduser()
    if getattr(sys, "frozen", False):
        return app_home() / "data"
    return project_root() / "data"


def token_path() -> Path:
    return app_home() / "access-token.txt"


def save_token(token: str, path: Path | None = None) -> Path:
    cleaned = str(token or "").strip()
    if len(normalize_token(cleaned)) < TOKEN_MIN_LENGTH:
        raise ValueError("访问口令至少需要 8 个有效字符。")
    target = Path(path) if path else token_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + ".tmp")
    temporary.write_text(cleaned + "\n", encoding="utf-8")
    try:
        os.chmod(temporary, 0o600)
    except OSError:
        pass
    os.replace(temporary, target)
    return target


def load_or_create_token(path: Path | None = None) -> str:
    target = Path(path) if path else token_path()
    try:
        if target.exists():
            existing = target.read_text(encoding="utf-8").strip()
            if len(normalize_token(existing)) >= TOKEN_MIN_LENGTH:
                return existing
    except OSError:
        pass
    token = generate_token()
    try:
        save_token(token, target)
    except OSError as exc:
        if sys.stderr is not None:
            print(f"警告：访问口令无法保存到 {target}：{exc}", file=sys.stderr)
    return token


def default_port(mode: str) -> int:
    return DEFAULT_LAN_PORT if mode == "lan" else DEFAULT_DESKTOP_PORT


def validate_port(value: int | str) -> int:
    try:
        port = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("端口必须是 1024–65535 之间的整数。") from exc
    if not MIN_PORT <= port <= MAX_PORT:
        raise ValueError("端口必须是 1024–65535 之间的整数。")
    return port


def resolve_binding(mode: str, host: str | None = None) -> tuple[str, bool]:
    """Return (listen host, auth_required) for a launcher mode."""
    if mode == "desktop":
        bind_host = host or "127.0.0.1"
        if not is_loopback_host(bind_host):
            raise ValueError("本机模式只能绑定 127.0.0.1 或 localhost。")
        auth_required = False
    elif mode == "lan":
        bind_host = host or "0.0.0.0"
        auth_required = True
    else:
        raise ValueError("运行方式只能是 desktop 或 lan。")
    if ":" in bind_host:
        raise ValueError("当前版本仅支持 IPv4 监听地址。")
    return bind_host, auth_required


def local_url_for(host: str, port: int) -> str:
    url_host = "127.0.0.1" if host in ("0.0.0.0", "") else host
    return f"http://{url_host}:{port}"


def lan_addresses() -> list[str]:
    """Best-effort list of non-loopback IPv4 addresses for display only."""
    found: set[str] = set()
    try:
        for info in socket.getaddrinfo(
            socket.gethostname(), None, socket.AF_INET, socket.SOCK_STREAM
        ):
            found.add(str(info[4][0]))
    except OSError:
        pass
    for target in ("10.255.255.255", "192.0.2.1"):
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            probe.settimeout(0.2)
            probe.connect((target, 1))
            found.add(str(probe.getsockname()[0]))
        except OSError:
            pass
        finally:
            probe.close()
    result: list[str] = []
    for address in found:
        try:
            parsed = ipaddress.ip_address(address)
        except ValueError:
            continue
        if isinstance(parsed, ipaddress.IPv4Address) and not (
            parsed.is_loopback
            or parsed.is_unspecified
            or parsed.is_link_local
            or parsed.is_multicast
        ):
            result.append(str(parsed))
    result.sort(key=lambda item: tuple(int(part) for part in item.split(".")))
    return result


def ensure_stdio() -> None:
    """PyInstaller windowed apps have no console; capture output in a log file."""
    if sys.stdout is not None and sys.stderr is not None:
        return
    stream = None
    try:
        log_dir = app_home() / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        log_file = log_dir / "launcher.log"
        if log_file.exists() and log_file.stat().st_size > 2_000_000:
            os.replace(log_file, log_file.with_name("launcher.old.log"))
        stream = open(log_file, "a", encoding="utf-8", buffering=1)
    except OSError:
        try:
            stream = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115
        except OSError:
            return
    if sys.stdout is None:
        sys.stdout = stream
    if sys.stderr is None:
        sys.stderr = stream


def show_message(title: str, message: str, *, error: bool = False) -> None:
    if os.name == "nt":
        try:
            user32 = ctypes.WinDLL("user32", use_last_error=True)
            user32.MessageBoxW.argtypes = [
                ctypes.c_void_p,
                ctypes.c_wchar_p,
                ctypes.c_wchar_p,
                ctypes.c_uint,
            ]
            user32.MessageBoxW.restype = ctypes.c_int
            user32.MessageBoxW(None, message, title, 0x10 if error else 0x40)
            return
        except Exception:
            pass
    if sys.stderr is not None:
        print(f"{title}: {message}", file=sys.stderr)


def _focus_launcher_window() -> None:
    if os.name != "nt":
        return
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.FindWindowW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p]
        user32.FindWindowW.restype = ctypes.c_void_p
        user32.ShowWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
        user32.SetForegroundWindow.argtypes = [ctypes.c_void_p]
        window = user32.FindWindowW(None, LAUNCHER_TITLE)
        if window:
            user32.ShowWindow(window, 9)
            user32.SetForegroundWindow(window)
    except Exception:
        pass


def acquire_launcher_mutex() -> bool:
    """Allow only one visible launcher window per Windows session."""
    global _LAUNCHER_MUTEX
    if os.name != "nt":
        return True
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.argtypes = [
            ctypes.c_void_p,
            ctypes.c_bool,
            ctypes.c_wchar_p,
        ]
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        handle = kernel32.CreateMutexW(
            None, False, "Local\\DesignProductionPlatform.Launcher"
        )
        if not handle:
            return True
        if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
            _focus_launcher_window()
            show_message(
                LAUNCHER_TITLE,
                "设计生产智能体平台已在运行。\n\n"
                "请切换到已打开的应用窗口；如果窗口在后台，请从任务栏恢复。",
            )
            return False
        _LAUNCHER_MUTEX = int(handle)
        return True
    except Exception:
        return True


class ServerRuntime:
    """A constructed HTTP server plus its worker thread, when started in GUI."""

    def __init__(
        self,
        *,
        mode: str,
        host: str,
        port: int,
        auth_required: bool,
        service: PlatformService,
        server,
        auth_manager: AuthManager | None,
        token: str | None,
    ) -> None:
        self.mode = mode
        self.host = host
        self.port = port
        self.auth_required = auth_required
        self.service = service
        self.server = server
        self.auth_manager = auth_manager
        self.token = token
        self._thread: threading.Thread | None = None
        self._closed = False

    @property
    def local_url(self) -> str:
        return local_url_for(self.host, self.port)

    def lan_urls(self) -> list[str]:
        if self.mode != "lan":
            return []
        if self.host in ("0.0.0.0", ""):
            return [f"http://{address}:{self.port}" for address in lan_addresses()]
        return [f"http://{self.host}:{self.port}"]

    def start_background(self) -> None:
        if self._thread is not None or self._closed:
            raise RuntimeError("服务已经启动或已经停止。")
        self._thread = threading.Thread(
            target=self.server.serve_forever,
            kwargs={"poll_interval": 0.25},
            name="design-platform-http",
            daemon=True,
        )
        self._thread.start()

    def serve_forever(self) -> None:
        try:
            self.server.serve_forever(poll_interval=0.25)
        finally:
            self._closed = True
            self.server.server_close()

    def stop(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self._thread is not None and self._thread.is_alive():
            self.server.shutdown()
        self.server.server_close()
        if self._thread is not None:
            self._thread.join(timeout=5)


def create_runtime(
    mode: str,
    port: int,
    data_dir: str | Path | None = None,
    *,
    token: str | None = None,
    host: str | None = None,
) -> ServerRuntime:
    """Create the service and bind its HTTP port, without serving yet."""
    mode = mode.strip().lower()
    validate_port(port)
    bind_host, auth_required = resolve_binding(mode, host)
    auth_manager: AuthManager | None = None
    if auth_required:
        if not token:
            token = load_or_create_token()
        auth_manager = AuthManager(token)
    else:
        token = None
    service = PlatformService(data_dir if data_dir is not None else default_data_dir())
    server = create_server(
        service,
        bind_host,
        port,
        auth_required=auth_required,
        auth_manager=auth_manager,
    )
    actual_port = int(server.server_address[1])
    return ServerRuntime(
        mode=mode,
        host=bind_host,
        port=actual_port,
        auth_required=auth_required,
        service=service,
        server=server,
        auth_manager=auth_manager,
        token=token,
    )


__all__ = [
    "APP_NAME",
    "APP_DIRNAME",
    "DEFAULT_DESKTOP_PORT",
    "DEFAULT_LAN_PORT",
    "LAUNCHER_TITLE",
    "MAX_PORT",
    "MIN_PORT",
    "ServerRuntime",
    "acquire_launcher_mutex",
    "app_home",
    "create_runtime",
    "default_data_dir",
    "default_port",
    "ensure_stdio",
    "lan_addresses",
    "load_or_create_token",
    "local_url_for",
    "project_root",
    "resolve_binding",
    "save_token",
    "show_message",
    "token_path",
    "validate_port",
]
