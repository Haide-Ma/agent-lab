"""Tkinter desktop launcher for the platform."""

from __future__ import annotations

import os
import subprocess
import sys
import webbrowser
from pathlib import Path

import tkinter as tk
from tkinter import messagebox

from . import resource_root, version
from .auth import generate_token
from .launcher import (
    LAUNCHER_TITLE,
    MAX_PORT,
    ServerRuntime,
    create_runtime,
    default_port,
    save_token,
    validate_port,
)


PAPER = "#f3eee3"
SURFACE = "#fbf8f0"
INK = "#15263a"
INK_2 = "#3d5064"
MUTED = "#6b7b8a"
LINE = "#cfc4b2"
NAVY = "#0e2234"
NAVY_HOVER = "#17334b"
CREAM = "#f7f1e4"
GOLD = "#946414"
RED = "#b44327"
TEAL = "#0e655e"
UI_FONT = "Microsoft YaHei UI"
MONO_FONT = "Cascadia Mono"
WRAP_MARGIN = 100


class LauncherApp:
    def __init__(
        self,
        root: tk.Tk,
        *,
        initial_mode: str,
        initial_port: int,
        data_dir: Path,
        token: str,
        open_browser: bool,
    ) -> None:
        self.root = root
        self.data_dir = Path(data_dir)
        self.open_browser = open_browser
        self.runtime: ServerRuntime | None = None
        self._lan_urls: list[str] = []
        self._last_mode = initial_mode
        self._closing = False
        self._feedback_job: str | None = None
        self._logo_image: tk.PhotoImage | None = None
        self._wrapped: list[tk.Label] = []
        self._footer_default = (
            f"演示数据 · 非正式工程文件  |  "
            f"外网访问须经 VPN 或 HTTPS 反向代理  |  V{version()}"
        )

        self.mode_var = tk.StringVar(value=initial_mode)
        self.port_var = tk.StringVar(value=str(initial_port))
        self.token_var = tk.StringVar(value=token)
        self.local_url_var = tk.StringVar(value="启动后生成访问地址")
        self.data_dir_var = tk.StringVar(value=str(self.data_dir))
        self.lan_url_var = tk.StringVar(value=(
            "启动后生成局域网地址"
            if initial_mode == "lan"
            else "仅内网共享模式可用"
        ))
        self.mode_desc_var = tk.StringVar()

        self.root.title(LAUNCHER_TITLE)
        self.root.configure(bg=PAPER)
        self.root.geometry("940x710")
        self.root.minsize(880, 680)
        try:
            icon = resource_root() / "assets" / "platform.ico"
            if icon.is_file():
                self.root.iconbitmap(default=str(icon))
        except tk.TclError:
            pass
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.bind("<Configure>", self._on_configure)

        self._build_header()
        self._build_footer()
        self._build_body()
        self._update_wraps()
        self._update_urls()
        self._refresh_controls()
        self.root.after(350, self._auto_start)

    # ------------------------------------------------------------------
    # layout helpers
    # ------------------------------------------------------------------
    def _label(self, parent: tk.Widget, text: str, **kwargs) -> tk.Label:
        options = {
            "bg": SURFACE,
            "fg": INK,
            "font": (UI_FONT, 10),
            "anchor": "w",
            "justify": "left",
        }
        options.update(kwargs)
        return tk.Label(parent, text=text, **options)

    def _wrapped_label(self, parent: tk.Widget, text: str, **kwargs) -> tk.Label:
        label = self._label(parent, text, **kwargs)
        self._wrapped.append(label)
        return label

    def _button(
        self,
        parent: tk.Widget,
        text: str,
        command,
        *,
        primary: bool = False,
    ) -> tk.Button:
        background = NAVY if primary else SURFACE
        hover = NAVY_HOVER if primary else "#ece4d5"
        button = tk.Button(
            parent,
            text=text,
            command=command,
            bg=background,
            fg=CREAM if primary else INK,
            activebackground=hover,
            activeforeground=CREAM if primary else INK,
            disabledforeground="#8fa0ad" if primary else "#9ca5ac",
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=LINE,
            highlightcolor=LINE,
            padx=12,
            pady=5,
            font=(UI_FONT, 9, "bold" if primary else "normal"),
            cursor="hand2",
        )

        def on_enter(_event) -> None:
            if str(button["state"]) != tk.DISABLED:
                button.configure(bg=hover)

        def on_leave(_event) -> None:
            if str(button["state"]) != tk.DISABLED:
                button.configure(bg=background)

        button.bind("<Enter>", on_enter)
        button.bind("<Leave>", on_leave)
        return button

    def _set_enabled(self, button: tk.Button, enabled: bool, *, primary: bool = False) -> None:
        button.configure(
            state=tk.NORMAL if enabled else tk.DISABLED,
            bg=(NAVY if enabled else "#d7d0c2") if primary else SURFACE,
        )

    def _entry(
        self,
        parent: tk.Widget,
        variable: tk.StringVar,
        *,
        width: int | None = None,
        state: str = "readonly",
        font: tuple | None = None,
        justify: str = "left",
    ) -> tk.Entry:
        options = {
            "textvariable": variable,
            "state": state,
            "relief": "solid",
            "bd": 1,
            "highlightthickness": 0,
            "bg": "#ffffff",
            "readonlybackground": "#ffffff",
            "disabledbackground": SURFACE,
            "disabledforeground": MUTED,
            "fg": INK,
            "insertbackground": INK,
            "font": font or (UI_FONT, 10),
            "justify": justify,
        }
        if width is not None:
            options["width"] = width
        return tk.Entry(parent, **options)

    def _card(self):
        card = tk.Frame(
            self.body,
            bg=SURFACE,
            highlightbackground=LINE,
            highlightcolor=LINE,
            highlightthickness=1,
        )
        card.pack(fill="x", pady=(0, 10))
        return card

    def _card_head(self, card: tk.Frame, kicker: str, title: str) -> None:
        head = tk.Frame(card, bg=SURFACE)
        head.pack(fill="x", padx=18, pady=(11, 7))
        labels = tk.Frame(head, bg=SURFACE)
        labels.pack(side="left")
        tk.Label(
            labels,
            text=kicker,
            bg=SURFACE,
            fg=RED,
            font=(MONO_FONT, 8, "bold"),
            anchor="w",
        ).pack(anchor="w")
        tk.Label(
            labels,
            text=title,
            bg=SURFACE,
            fg=INK,
            font=(UI_FONT, 12, "bold"),
            anchor="w",
        ).pack(anchor="w", pady=(1, 0))

    def _row(
        self,
        card: tk.Frame,
        label_text: str,
        variable: tk.StringVar,
        *,
        buttons: list[tuple[str, object, bool, str]] | None = None,
        font: tuple | None = None,
    ) -> tk.Entry:
        row = tk.Frame(card, bg=SURFACE)
        row.pack(fill="x", padx=18, pady=(0, 8))
        right = tk.Frame(row, bg=SURFACE)
        right.pack(side="right")
        for text, command, primary, name in buttons or []:
            button = self._button(right, text, command, primary=primary)
            button.pack(side="left", padx=(6, 0))
            setattr(self, name, button)
        tk.Label(
            row,
            text=label_text,
            width=9,
            anchor="w",
            bg=SURFACE,
            fg=INK_2,
            font=(UI_FONT, 9),
        ).pack(side="left")
        entry = self._entry(row, variable, font=font)
        entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        return entry

    def _update_wraps(self, event=None) -> None:
        width = self.root.winfo_width()
        if event is not None:
            width = event.width
        available = max(260, width - WRAP_MARGIN)
        for label in self._wrapped:
            label.configure(wraplength=available)

    def _on_configure(self, event) -> None:
        if event.widget is self.root:
            self._update_wraps(event)

    # ------------------------------------------------------------------
    # window pieces
    # ------------------------------------------------------------------
    def _build_header(self) -> None:
        header = tk.Frame(self.root, bg=NAVY, height=76)
        header.pack(fill="x")
        header.pack_propagate(False)
        left = tk.Frame(header, bg=NAVY)
        left.pack(side="left", fill="y", padx=26)
        logo = resource_root() / "assets" / "platform-64.png"
        if logo.is_file():
            try:
                self._logo_image = tk.PhotoImage(file=str(logo))
                tk.Label(left, image=self._logo_image, bg=NAVY, bd=0).pack(
                    side="left", padx=(0, 12)
                )
            except tk.TclError:
                self._logo_image = None
        text = tk.Frame(left, bg=NAVY)
        text.pack(side="left")
        tk.Label(
            text,
            text="设计生产智能体平台",
            bg=NAVY,
            fg=CREAM,
            font=(UI_FONT, 15, "bold"),
            anchor="w",
        ).pack(anchor="w")
        tk.Label(
            text,
            text="DESKTOP LAUNCHER · LOCAL / TRUSTED LAN",
            bg=NAVY,
            fg="#a9bccb",
            font=(MONO_FONT, 8),
            anchor="w",
        ).pack(anchor="w")
        right = tk.Frame(header, bg=NAVY)
        right.pack(side="right", padx=26)
        tk.Label(
            right,
            text=f"V{version()}",
            bg=NAVY,
            fg=CREAM,
            font=(MONO_FONT, 10, "bold"),
            anchor="e",
        ).pack(anchor="e")
        tk.Label(
            right,
            text="演示适配器 · 非正式工程文件",
            bg=NAVY,
            fg="#e8b35b",
            font=(UI_FONT, 8),
            anchor="e",
        ).pack(anchor="e")
        tk.Frame(self.root, bg=GOLD, height=3).pack(fill="x")

    def _build_footer(self) -> None:
        footer = tk.Frame(self.root, bg=PAPER)
        footer.pack(side="bottom", fill="x", padx=26, pady=(0, 8))
        self.footer_label = tk.Label(
            footer,
            text=self._footer_default,
            bg=PAPER,
            fg=MUTED,
            font=(UI_FONT, 8),
            anchor="w",
        )
        self.footer_label.pack(fill="x")

    def _build_body(self) -> None:
        self.body = tk.Frame(self.root, bg=PAPER)
        self.body.pack(fill="both", expand=True, padx=26, pady=(13, 2))
        self._build_mode_card()
        self._build_access_card()
        self._build_data_card()

    def _build_mode_card(self) -> None:
        card = self._card()
        self._card_head(card, "RUN MODE", "选择运行方式")
        radios = tk.Frame(card, bg=SURFACE)
        radios.pack(fill="x", padx=18)
        self.mode_radios: list[tk.Radiobutton] = []
        for value, text in (
            ("desktop", "仅本机（推荐）"),
            ("lan", "内网共享（需口令）"),
        ):
            radio = tk.Radiobutton(
                radios,
                text=text,
                value=value,
                variable=self.mode_var,
                command=self._on_mode_change,
                bg=SURFACE,
                fg=INK,
                activebackground=SURFACE,
                activeforeground=INK,
                selectcolor="#ffffff",
                highlightthickness=0,
                bd=0,
                font=(UI_FONT, 10),
                anchor="w",
            )
            radio.pack(side="left", padx=(0, 24))
            self.mode_radios.append(radio)
        self.mode_desc = self._wrapped_label(
            card,
            "",
            bg=SURFACE,
            fg=INK_2,
            font=(UI_FONT, 9),
        )
        self.mode_desc.pack(fill="x", padx=18, pady=(2, 10))

        controls = tk.Frame(card, bg=SURFACE)
        controls.pack(fill="x", padx=18, pady=(0, 11))
        tk.Label(
            controls,
            text="端口",
            bg=SURFACE,
            fg=INK_2,
            font=(UI_FONT, 9),
        ).pack(side="left")
        self.port_entry = tk.Entry(
            controls,
            textvariable=self.port_var,
            width=7,
            justify="center",
            relief="solid",
            bd=1,
            highlightthickness=0,
            bg="#ffffff",
            disabledbackground=SURFACE,
            disabledforeground=MUTED,
            fg=INK,
            font=(MONO_FONT, 10),
        )
        self.port_entry.pack(side="left", padx=(6, 10))
        self.start_btn = self._button(controls, "启动服务", self.start_service, primary=True)
        self.start_btn.pack(side="left")
        self.stop_btn = self._button(controls, "停止服务", self.stop_service)
        self.stop_btn.pack(side="left", padx=(7, 0))
        self.status_label = tk.Label(
            controls,
            text="● 未启动",
            bg=SURFACE,
            fg=MUTED,
            font=(UI_FONT, 9),
        )
        self.status_label.pack(side="right")

    def _build_access_card(self) -> None:
        card = self._card()
        self._card_head(card, "WORKBENCH ACCESS", "访问工作台")
        self.local_url_entry = self._row(
            card,
            "本机地址",
            self.local_url_var,
            buttons=[
                ("打开工作台", self.open_workbench, True, "open_btn"),
                ("复制地址", self.copy_local_url, False, "copy_local_btn"),
            ],
            font=(MONO_FONT, 9),
        )
        self.lan_url_entry = self._row(
            card,
            "内网地址",
            self.lan_url_var,
            buttons=[
                ("复制内网地址", self.copy_lan_url, False, "copy_lan_btn"),
            ],
            font=(MONO_FONT, 9),
        )
        self.token_entry = self._row(
            card,
            "访问口令",
            self.token_var,
            buttons=[
                ("复制口令", self.copy_token, False, "copy_token_btn"),
                ("更换口令", self.rotate_token, False, "rotate_token_btn"),
            ],
            font=(MONO_FONT, 11, "bold"),
        )
        self._wrapped_label(
            card,
            "内网共享时，口令只保护访问入口；页头的“演示身份”仍是本地切换，不是真实账号。"
            "HTTP 未加密，只在可信内网使用。",
            bg=SURFACE,
            fg=INK_2,
            font=(UI_FONT, 9),
        ).pack(fill="x", padx=18, pady=(0, 11))

    def _build_data_card(self) -> None:
        card = self._card()
        self._card_head(card, "DATA & NETWORK BOUNDARY", "数据与网络边界")
        self.data_dir_entry = self._row(
            card,
            "数据目录",
            self.data_dir_var,
            buttons=[
                ("打开文件夹", self.open_data_dir, False, "open_data_btn"),
            ],
            font=(UI_FONT, 9),
        )
        self._wrapped_label(
            card,
            "外网访问不要直接映射 8765 / 8766 端口：请先接入公司 VPN，或由 IT 通过 "
            "HTTPS 反向代理并配置访问控制。内网共享首次启动若出现 Windows 防火墙提示，"
            "只允许专用网络。当前版本不提供公网发布，也不是生产级 SSO / RBAC。",
            bg=SURFACE,
            fg=INK_2,
            font=(UI_FONT, 9),
        ).pack(fill="x", padx=18, pady=(0, 11))

    # ------------------------------------------------------------------
    # state and actions
    # ------------------------------------------------------------------
    def _update_urls(self) -> None:
        if self.runtime is not None:
            self.local_url_var.set(self.runtime.local_url)
            if self.runtime.mode == "lan":
                self._lan_urls = self.runtime.lan_urls()
                self.lan_url_var.set(
                    "    ".join(self._lan_urls)
                    if self._lan_urls
                    else "未检测到局域网 IPv4 地址，请检查网络适配器"
                )
            else:
                self._lan_urls = []
                self.lan_url_var.set("仅内网共享模式可用")
        else:
            self._lan_urls = []
            self.local_url_var.set("启动后生成访问地址")
            self.lan_url_var.set(
                "启动后生成局域网地址"
                if self.mode_var.get() == "lan"
                else "仅内网共享模式可用"
            )

    def _refresh_controls(self) -> None:
        running = self.runtime is not None
        is_lan = self.mode_var.get() == "lan"
        if is_lan:
            self.mode_desc.configure(
                text="绑定 0.0.0.0，同一局域网设备可通过内网地址访问；必须输入访问口令。"
                "仅用于受信任内网，不要直接暴露到公网。"
            )
        else:
            self.mode_desc.configure(
                text="只绑定 127.0.0.1，只有这台电脑的浏览器可以访问；不需要访问口令，"
                "也不会监听局域网。"
            )
        for radio in self.mode_radios:
            radio.configure(state=tk.DISABLED if running else tk.NORMAL)
        self.port_entry.configure(state=tk.DISABLED if running else tk.NORMAL)
        self._set_enabled(self.start_btn, not running, primary=True)
        self._set_enabled(self.stop_btn, running)
        self._set_enabled(self.open_btn, running, primary=True)
        self._set_enabled(self.copy_local_btn, running)
        self._set_enabled(self.copy_lan_btn, bool(running and is_lan and self._lan_urls))
        self.token_entry.configure(state="readonly" if is_lan else tk.DISABLED)
        self._set_enabled(self.copy_token_btn, is_lan)
        self._set_enabled(self.rotate_token_btn, is_lan)
        if running:
            port_text = f"● 运行中 · 端口 {self.runtime.port}"  # type: ignore[union-attr]
            self.status_label.configure(text=port_text, fg=TEAL)
        else:
            self.status_label.configure(text="● 未启动", fg=MUTED)

    def _on_mode_change(self) -> None:
        if self.runtime is not None:
            return
        new_mode = self.mode_var.get()
        old_mode = self._last_mode
        if (
            old_mode != new_mode
            and self.port_var.get().strip() == str(default_port(old_mode))
        ):
            self.port_var.set(str(default_port(new_mode)))
        self._last_mode = new_mode
        self._update_urls()
        self._refresh_controls()

    def _auto_start(self) -> None:
        if not self._closing:
            self.start_service()

    def start_service(self) -> None:
        if self.runtime is not None:
            return
        mode = self.mode_var.get()
        try:
            requested = validate_port(self.port_var.get())
        except ValueError as exc:
            messagebox.showerror("端口无效", str(exc), parent=self.root)
            return
        self.status_label.configure(text="● 正在启动…", fg=GOLD)
        self.root.update_idletasks()
        runtime: ServerRuntime | None = None
        last_error: Exception | None = None
        for offset in range(21):
            candidate = requested + offset
            if candidate > MAX_PORT:
                break
            try:
                runtime = create_runtime(
                    mode,
                    candidate,
                    self.data_dir,
                    token=self.token_var.get().strip() if mode == "lan" else None,
                )
                break
            except OSError as exc:
                last_error = exc
                continue
            except Exception as exc:
                last_error = exc
                break
        if runtime is None:
            self._refresh_controls()
            messagebox.showerror(
                "启动失败",
                f"无法启动工作台服务：{last_error}\n\n请检查端口是否被占用、数据目录是否可写。",
                parent=self.root,
            )
            return
        try:
            runtime.start_background()
        except Exception as exc:
            try:
                runtime.server.server_close()
            except Exception:
                pass
            self._refresh_controls()
            messagebox.showerror("启动失败", f"无法启动工作台服务：{exc}", parent=self.root)
            return
        self.runtime = runtime
        self.port_var.set(str(runtime.port))
        self._update_urls()
        self._refresh_controls()
        if runtime.port != requested:
            self._flash(
                f"端口 {requested} 已被占用，已自动改用 {runtime.port}。",
                duration=6000,
            )
        if self.open_browser:
            self.open_workbench()

    def stop_service(self) -> None:
        runtime = self.runtime
        self.runtime = None
        self._lan_urls = []
        if runtime is not None:
            try:
                runtime.stop()
            except Exception as exc:
                messagebox.showerror("停止失败", f"停止服务时出现问题：{exc}", parent=self.root)
        self._update_urls()
        self._refresh_controls()

    def open_workbench(self) -> None:
        if self.runtime is None:
            return
        try:
            webbrowser.open(self.runtime.local_url)
        except Exception as exc:
            messagebox.showerror("无法打开浏览器", str(exc), parent=self.root)

    def _copy_text(self, text: str, confirmation: str) -> None:
        if not text:
            return
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
            self.root.update_idletasks()
        except tk.TclError:
            return
        self._flash(confirmation)

    def copy_local_url(self) -> None:
        if self.runtime is not None:
            self._copy_text(self.local_url_var.get(), "已复制本机访问地址。")

    def copy_lan_url(self) -> None:
        if self.runtime is not None and self.runtime.mode == "lan" and self._lan_urls:
            message = "已复制内网访问地址。"
            if len(self._lan_urls) > 1:
                message = "已复制列表中的第一个内网地址；其他地址可在输入框中手动选择。"
            self._copy_text(self._lan_urls[0], message)

    def copy_token(self) -> None:
        if self.mode_var.get() == "lan":
            self._copy_text(self.token_var.get(), "已复制访问口令。")

    def rotate_token(self) -> None:
        if self.mode_var.get() != "lan":
            return
        if self.runtime is not None and self.runtime.auth_manager is not None:
            new_token = self.runtime.auth_manager.rotate_token()
        else:
            new_token = generate_token()
        saved = True
        try:
            save_token(new_token)
        except OSError as exc:
            saved = False
            save_message = str(exc)
        self.token_var.set(new_token)
        if self.runtime is not None:
            self.runtime.token = new_token
        if saved:
            messagebox.showinfo(
                "访问口令已更换",
                "已生成新口令。所有已登录的设备需要重新输入新口令。\n\n"
                "新口令已保存，下次启动继续使用。",
                parent=self.root,
            )
        else:
            messagebox.showwarning(
                "新口令未保存",
                "已生成新口令，所有现有登录立即失效。\n"
                f"但口令文件暂时无法写入：{save_message}\n\n"
                "当前窗口仍显示并使用新口令；请检查用户目录权限。",
                parent=self.root,
            )

    def open_data_dir(self) -> None:
        try:
            self.data_dir.mkdir(parents=True, exist_ok=True)
            if os.name == "nt":
                os.startfile(str(self.data_dir))  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(self.data_dir)])
            else:
                subprocess.Popen(["xdg-open", str(self.data_dir)])
        except Exception as exc:
            messagebox.showerror("无法打开数据目录", str(exc), parent=self.root)

    def _flash(self, message: str, *, duration: int = 2800) -> None:
        if self._feedback_job is not None:
            try:
                self.root.after_cancel(self._feedback_job)
            except tk.TclError:
                pass
        self.footer_label.configure(text=message, fg=INK_2)
        self._feedback_job = self.root.after(duration, self._restore_footer)

    def _restore_footer(self) -> None:
        self._feedback_job = None
        if not self._closing:
            self.footer_label.configure(text=self._footer_default, fg=MUTED)

    def _on_close(self) -> None:
        self._closing = True
        if self.runtime is not None:
            runtime = self.runtime
            self.runtime = None
            try:
                runtime.stop()
            except Exception:
                pass
        self.root.destroy()


def run_launcher(
    *,
    initial_mode: str = "desktop",
    initial_port: int | None = None,
    data_dir: Path | None = None,
    token: str = "",
    open_browser: bool = True,
) -> None:
    if data_dir is None:
        raise ValueError("桌面启动器需要数据目录。")
    mode = initial_mode if initial_mode in ("desktop", "lan") else "desktop"
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        raise RuntimeError(
            "无法打开桌面窗口；当前会话可能没有图形界面，请改用 --headless。"
        ) from exc
    try:
        LauncherApp(
            root,
            initial_mode=mode,
            initial_port=initial_port if initial_port is not None else default_port(mode),
            data_dir=data_dir,
            token=token,
            open_browser=open_browser,
        )
        root.mainloop()
    except Exception:
        try:
            root.destroy()
        except Exception:
            pass
        raise


__all__ = ["LauncherApp", "run_launcher"]
