"""路径安全守卫。

对应原发布包「智能体访问说明.json」里的分区权限：
* **只读**：`00_治理规则`、`01_企业知识库`、`02_工程项目库\\<项目>\\02_设计图纸`
* **可写**：`06_Agent协同工作区\\<各区>\\输出`、`02_工程项目库\\<项目>\\元数据.json`、`99_临时沙盒`
* **禁写**：`01_企业知识库`（改则另存新版）、`02_工程项目库\\<项目>\\02_设计图纸`（图纸正本）

智能体只暴露两种最安全的操作：**整库只读** + **仅沙盒可写**，
比「可写范围」更保守，避免误伤知识库。
"""

from __future__ import annotations

import os
from pathlib import Path


class PathGuardError(ValueError):
    """越界或非法路径。"""


# 数据根目录：默认 D:\资料库，可用 ZC_DATA_ROOT 覆盖（测试用）
DATA_ROOT = Path(os.getenv("ZC_DATA_ROOT", r"D:\资料库")).resolve()

# 允许写入的子目录（相对 DATA_ROOT）
WRITE_SUBDIRS = ("99_临时沙盒", "04_AI预处理")


def _is_within(target: Path, root: Path) -> bool:
    try:
        target.relative_to(root)
        return True
    except ValueError:
        return False


def _to_path(raw: str) -> Path:
    text = (raw or "").strip().strip('"').strip("'")
    if not text:
        raise PathGuardError("路径为空")
    p = Path(text)
    if not p.is_absolute():
        p = DATA_ROOT / p
    return p.resolve()


def resolve_read(raw: str) -> Path:
    """解析一个只读路径：必须在数据根目录内且是已存在的文件。"""
    target = _to_path(raw)
    if not _is_within(target, DATA_ROOT):
        raise PathGuardError(f"越界：{raw!r} 不在数据根目录 {DATA_ROOT} 内")
    if not target.exists():
        raise PathGuardError(f"文件不存在：{raw}")
    if not target.is_file():
        raise PathGuardError(f"不是文件：{raw}")
    return target


def resolve_write(raw: str) -> Path:
    """解析一个可写路径：只允许落在沙盒类目录内。"""
    target = _to_path(raw)
    allowed = [DATA_ROOT / sub for sub in WRITE_SUBDIRS]
    if not any(_is_within(target, a) for a in allowed):
        names = "、".join(WRITE_SUBDIRS)
        raise PathGuardError(f"禁止写入 {raw!r}：只允许写入 {names}")
    if target.suffix == "":
        raise PathGuardError(f"必须指定文件名：{raw}")
    return target


def relative_display(path: Path) -> str:
    """转成相对数据根目录的展示路径（避免把绝对路径塞进提示词）。"""
    try:
        return str(path.relative_to(DATA_ROOT)).replace("\\", "/")
    except ValueError:
        return str(path)


__all__ = [
    "DATA_ROOT",
    "WRITE_SUBDIRS",
    "PathGuardError",
    "relative_display",
    "resolve_read",
    "resolve_write",
]
