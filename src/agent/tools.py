"""工具集：智能体可以调用的函数。

设计原则：
1. 每个工具只做一件小事，参数与返回值都带类型和文档，模型才能正确选择；
2. 工具本身不依赖网络，便于离线单测；
3. 副作用类工具（写文件等）一律限制在工作区内。
"""

from __future__ import annotations

import ast
import operator
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from langchain_core.tools import tool

# ---------------------------------------------------------------------------
# 1) 时间
# ---------------------------------------------------------------------------


@tool
def get_current_time(timezone: str = "Asia/Shanghai") -> str:
    """返回指定时区的当前时间。

    Args:
        timezone: IANA 时区名，例如 "Asia/Shanghai"、"UTC"、"America/New_York"。
    """
    try:
        tz = ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError):
        return f"错误：无法识别的时区 {timezone!r}，请使用 IANA 名称，例如 Asia/Shanghai。"
    now = datetime.now(tz)
    return now.strftime("%Y-%m-%d %H:%M:%S %Z（%A）")


# ---------------------------------------------------------------------------
# 2) 四则运算（安全的 AST 求值，不用 eval）
# ---------------------------------------------------------------------------

_BIN_OPS: dict[type[ast.operator], object] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARY_OPS: dict[type[ast.unaryop], object] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}


def _eval_node(node: ast.AST) -> float | int:
    if isinstance(node, ast.Expression):
        return _eval_node(node.body)
    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(node.value, int | float):
            raise ValueError("只允许数字常量")
        return node.value
    if isinstance(node, ast.BinOp):
        op = _BIN_OPS.get(type(node.op))
        if op is None:
            raise ValueError(f"不支持的运算符：{type(node.op).__name__}")
        left, right = _eval_node(node.left), _eval_node(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 128:
            raise ValueError("指数过大")
        return op(left, right)  # type: ignore[operator]
    if isinstance(node, ast.UnaryOp):
        op = _UNARY_OPS.get(type(node.op))
        if op is None:
            raise ValueError(f"不支持的一元运算符：{type(node.op).__name__}")
        return op(_eval_node(node.operand))  # type: ignore[operator]
    raise ValueError(f"不支持的语法节点：{type(node).__name__}")


@tool
def calculate(expression: str) -> str:
    """计算一个算术表达式，支持 + - * / // % ** 与括号。

    Args:
        expression: 例如 "(12 + 8) * 3 / 2"。
    """
    if not expression or not expression.strip():
        return "错误：表达式为空。"
    if len(expression) > 200:
        return "错误：表达式过长（上限 200 字符）。"
    try:
        tree = ast.parse(expression, mode="eval")
        result = _eval_node(tree)
    except ZeroDivisionError:
        return "错误：除数不能为零。"
    except SyntaxError:
        return f"错误：表达式语法不正确：{expression!r}。"
    except ValueError as exc:
        return f"错误：{exc}。"
    if isinstance(result, float) and result.is_integer():
        result = int(result)
    return f"{expression} = {result}"


# ---------------------------------------------------------------------------
# 3) 文本统计
# ---------------------------------------------------------------------------


@tool
def text_stats(text: str) -> str:
    """统计一段文本的字符数、去重后字符数、行数与词数（按空白切分）。

    Args:
        text: 待统计的文本。
    """
    chars = len(text)
    unique = len(set(text))
    lines = text.count("\n") + 1 if text else 0
    words = len(text.split())
    return f"字符数={chars}，去重字符数={unique}，行数={lines}，词数={words}"


# ---------------------------------------------------------------------------
# 4) 只读查看工作区文件（强制限制在项目根目录内）
# ---------------------------------------------------------------------------

WORKSPACE_ROOT = Path(__file__).resolve().parents[2]


@tool
def read_project_file(relative_path: str, max_chars: int = 4000) -> str:
    """读取项目工作区内的文本文件内容（只读，禁止越界）。

    Args:
        relative_path: 相对于项目根目录的路径，例如 "README.md"。
        max_chars: 最多返回的字符数，默认 4000。
    """
    target = (WORKSPACE_ROOT / relative_path).resolve()
    try:
        target.relative_to(WORKSPACE_ROOT)
    except ValueError:
        return f"错误：路径 {relative_path!r} 超出项目工作区，已拒绝。"
    if not target.is_file():
        return f"错误：文件不存在：{relative_path}"
    if target.stat().st_size > 512 * 1024:
        return "错误：文件超过 512 KB，请改用其他方式读取。"
    try:
        content = target.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return f"错误：读取失败：{exc}"
    if len(content) > max_chars:
        return content[:max_chars] + f"\n…（已截断，原文 {len(content)} 字符）"
    return content


ALL_TOOLS = [get_current_time, calculate, text_stats, read_project_file]
