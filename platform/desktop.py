"""Windows desktop entry point for the design production platform.

Running without arguments opens the Tk launcher (auto-starting local mode).
``--headless`` is intended for automated checks and advanced LAN/reverse-proxy
setups. Normal users should use the desktop shortcut built by the scripts.
"""

from __future__ import annotations

import argparse
import sys
import traceback
import webbrowser
from pathlib import Path

from platform_app import version
from platform_app.launcher import (
    APP_NAME,
    LAUNCHER_TITLE,
    acquire_launcher_mutex,
    app_home,
    create_runtime,
    default_data_dir,
    default_port,
    ensure_stdio,
    load_or_create_token,
    save_token,
    show_message,
    validate_port,
)
from platform_app.server import is_loopback_host


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="DesignPlatform",
        description=f"{APP_NAME} V{version()} 桌面/内网启动器",
    )
    parser.add_argument(
        "--mode",
        choices=("desktop", "lan"),
        default=None,
        help="desktop=仅本机（推荐），lan=内网共享（需访问口令）",
    )
    parser.add_argument(
        "--host",
        default=None,
        help="监听地址；仅与 --headless 一起使用。lan 模式可指定具体网卡地址。",
    )
    parser.add_argument("--port", type=int, default=None, help="监听端口（1024–65535）")
    parser.add_argument("--data-dir", default=None, help="SQLite 与成果文件目录")
    parser.add_argument(
        "--token",
        default=None,
        help="共享模式访问口令（至少 8 个有效字符）。GUI 模式会保存到用户目录。",
    )
    parser.add_argument(
        "--headless",
        action="store_true",
        help="不打开窗口，以命令行服务方式运行（用于自动化或由 IT 托管）",
    )
    browser = parser.add_mutually_exclusive_group()
    browser.add_argument(
        "--open-browser",
        action="store_true",
        help="headless 启动后也自动打开浏览器（默认不打开）",
    )
    browser.add_argument(
        "--no-browser",
        action="store_true",
        help="窗口启动时不自动打开浏览器",
    )
    parser.add_argument("--version", action="store_true", help="显示版本后退出")
    return parser


def _resolve_data_dir(value: str | None) -> Path:
    if value:
        return Path(value).expanduser().resolve()
    return default_data_dir()


def _headless_error(message: str) -> None:
    target = sys.stderr or sys.stdout
    if target is not None:
        print(message, file=target)


def _run_headless(args: argparse.Namespace) -> int:
    mode = args.mode
    if mode is None:
        mode = "lan" if args.host and not is_loopback_host(args.host) else "desktop"
    try:
        port = validate_port(args.port if args.port is not None else default_port(mode))
    except ValueError as exc:
        _headless_error(str(exc))
        return 2
    data_dir = _resolve_data_dir(args.data_dir)
    try:
        runtime = create_runtime(
            mode,
            port,
            data_dir,
            token=args.token.strip() if args.token else None,
            host=args.host,
        )
    except (OSError, ValueError) as exc:
        _headless_error(f"启动失败：{exc}")
        return 1
    print(f"{APP_NAME} V{version()} · headless")
    print(f"运行方式：{mode}（{'内网共享' if mode == 'lan' else '仅本机'}）")
    print(f"监听地址：{runtime.host}:{runtime.port}")
    print(f"本机地址：{runtime.local_url}")
    if runtime.mode == "lan":
        lan_urls = runtime.lan_urls()
        if lan_urls:
            print("内网地址：" + "    ".join(lan_urls))
        if runtime.auth_required and runtime.token:
            print(f"访问口令：{runtime.token}")
        print("已启用访问口令。")
    else:
        print("本机模式：不需要访问口令，不监听局域网。")
    print(f"数据目录：{runtime.service.data_dir}")
    print("HTTP 仅适合受信任内网；外网请经 VPN 或 HTTPS 反向代理访问。")
    print("提示：当前专业成果由离线演示适配器生成，不是正式工程文件。")
    if args.open_browser:
        webbrowser.open(runtime.local_url)
    try:
        runtime.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止。")
    return 0


def main(argv: list[str] | None = None) -> int:
    ensure_stdio()
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.version:
        print(f"{APP_NAME} v{version()}")
        return 0
    if args.host and not args.headless:
        parser.error("--host 只能与 --headless 一起使用；窗口模式会自动选择监听方式。")
    if args.headless:
        return _run_headless(args)

    mode = args.mode or "desktop"
    try:
        port = validate_port(args.port if args.port is not None else default_port(mode))
    except ValueError as exc:
        show_message(LAUNCHER_TITLE, str(exc), error=True)
        return 2
    if not acquire_launcher_mutex():
        return 0

    data_dir = _resolve_data_dir(args.data_dir)
    try:
        if args.token is not None:
            token = args.token.strip()
            save_token(token)
        else:
            token = load_or_create_token()
    except (OSError, ValueError) as exc:
        show_message(
            LAUNCHER_TITLE,
            f"无法初始化访问口令：{exc}\n\n请检查当前 Windows 用户目录的写入权限。",
            error=True,
        )
        return 1

    try:
        from platform_app.gui import run_launcher

        run_launcher(
            initial_mode=mode,
            initial_port=port,
            data_dir=data_dir,
            token=token,
            open_browser=not args.no_browser,
        )
    except Exception as exc:
        traceback.print_exc()
        show_message(
            LAUNCHER_TITLE,
            f"界面启动失败：{exc}\n\n"
            f"排查日志通常位于：{app_home() / 'logs' / 'launcher.log'}",
            error=True,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
