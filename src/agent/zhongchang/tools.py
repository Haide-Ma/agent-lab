"""暴露给大模型的工具。

每个工具都返回**可直接粘进回答的文本**：带上标准号、条文号、页码、相对路径，
这样模型不需要自己拼引用，也就不容易编造。

安全边界
--------
* 所有读取都经过 ``paths.resolve_read``，限制在 ``D:\\资料库`` 内；
* 唯一可写的工具是 ``write_to_sandbox``，且只能写 ``99_临时沙盒`` / ``04_AI预处理``；
* 知识库以只读方式打开（``PRAGMA query_only=1``），工具层面没有任何删改接口。
"""

from __future__ import annotations

from typing import Any

from langchain_core.tools import tool

from agent.zhongchang import paths
from agent.zhongchang.kb import KnowledgeBase, open_kb, render_citations

# ---------------------------------------------------------------------------
# 知识库实例（测试可注入）
# ---------------------------------------------------------------------------

_KB: KnowledgeBase | None = None


def get_kb() -> KnowledgeBase:
    """进程内复用的只读知识库。"""
    global _KB
    if _KB is None:
        _KB = open_kb()
    return _KB


def set_kb(kb: KnowledgeBase | None) -> None:
    """替换知识库实例（供测试注入临时库）。"""
    global _KB
    _KB = kb


# ---------------------------------------------------------------------------
# 工具
# ---------------------------------------------------------------------------


@tool
def search_standards(
    query: str = "",
    profession: str = "",
    region: str = "",
    limit: int = 8,
) -> str:
    """在规范台账中检索**现行有效**的标准/图集。

    只返回未废止的条目；想核验某个标准号是否过期，请用 check_standard_status。

    Args:
        query: 标准号、图集号或名称关键词，例如 "GB 50016"、"防火"、"22G101"。留空表示按专业浏览。
        profession: 限定专业，取值：建筑/结构/给排水/暖通/电气/消防/概算/综合。
        region: 限定地区，取值：全国/甘肃省/甘南州。
        limit: 最多返回条数，默认 8。
    """
    kb = get_kb()
    items = kb.search_standards(
        query,
        profession=profession or None,
        region=region or None,
        limit=max(1, min(int(limit or 8), 30)),
    )
    if not items:
        return (
            f"台账中未检索到现行有效的标准（查询：{query or '全部'}"
            f"{'，专业：' + profession if profession else ''}）。"
            "请提示用户资料不足，不要编造标准号。"
        )
    head = f"命中 {len(items)} 条现行有效的标准/图集：\n"
    return head + render_citations(items)


@tool
def check_standard_status(code: str) -> str:
    """核验标准号/图集号是否现行有效；已废止的会给出替代标准。

    引用任何标准号之前都应该先调用本工具。

    Args:
        code: 标准号或图集号，例如 "GB 50016-2014"、"GB50016"、"22G101-1"。
    """
    kb = get_kb()
    result = kb.check_standard_status(code)
    verdict = result["verdict"]
    current = result["current"]
    deprecated = result["deprecated"]

    lines = [f"核验 {code}：{verdict}"]
    if current:
        lines.append("现行版本：")
        lines.extend(c.render(i) for i, c in enumerate(current, start=1))
    if deprecated:
        lines.append("已废止版本（不得引用为现行依据）：")
        lines.extend(c.render(i) for i, c in enumerate(deprecated, start=1))
    if verdict == "未收录":
        lines.append(
            "台账未收录该编号。请只依据用户提供的原文回答，并明确告知「库内没有该标准号，需补充原文」。"
        )
    return "\n".join(lines)


@tool
def three_tier_search(
    query: str,
    profession: str = "",
    region: str = "",
    limit: int = 6,
) -> str:
    """对已入库的资料做三级检索（结构化过滤 → 关键词/编号 → 语义补充）。

    只在用户提问涉及库内资料时使用；返回结果已带页码/条文号，可直接作为回答依据。

    Args:
        query: 自然语言问题，或标准号、条文号，例如 "防火分区怎么划分"、"GB50016 5.3.1"。
        profession: 限定专业，取值见 search_standards。
        region: 限定地区，取值：全国/甘肃省/甘南州。
        limit: 最多返回条数，默认 6。
    """
    kb = get_kb()
    items = kb.three_tier_search(
        query,
        profession=profession or None,
        region=region or None,
        limit=max(1, min(int(limit or 6), 20)),
    )
    if not items:
        return (
            "库内没有命中任何资料。请如实告诉用户「资料不足」，并建议补充原文后再定；"
            "不得用记忆中的规范内容代替检索结果。"
        )
    lines = [f"三级检索命中 {len(items)} 条（按相关度排序）："]
    for i, c in enumerate(items, start=1):
        lines.append(c.render(i))
        if c.content:
            snippet = c.content.replace("\n", " ")[:160]
            lines.append(f"    摘录：{snippet}")
    return "\n".join(lines)


@tool
def review_queue(limit: int = 10) -> str:
    """查看审核中心的待处理项（过期、重复、条文冲突、OCR 低置信等）。

    Args:
        limit: 最多返回条数，默认 10。
    """
    kb = get_kb()
    items = kb.review_queue(limit=max(1, min(int(limit or 10), 50)))
    if not items:
        return "审核中心当前没有待处理项。"
    lines = [f"审核中心待处理 {len(items)} 项："]
    for it in items:
        lines.append(
            f"- #{it['id']} [{it['severity']}] {it['kind']}：{it['title']}"
            + (f"（{it['detail'][:80]}）" if it.get("detail") else "")
        )
    return "\n".join(lines)


@tool
def read_source_file(relative_path: str, max_chars: int = 3000) -> str:
    """只读查看 D:\\资料库 下的原件内容（禁止写入）。

    Args:
        relative_path: 相对 D:\\资料库 的路径，例如 "01_企业知识库/01_设计规范标准/xx.pdf.txt"。
        max_chars: 最多返回字符数，默认 3000。
    """
    try:
        path = paths.resolve_read(relative_path)
    except paths.PathGuardError as exc:
        return f"错误：{exc}"

    if path.stat().st_size > 8 * 1024 * 1024:
        return "错误：文件超过 8 MB，请改用 OCR / 摘录流程处理。"
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return f"错误：读取失败：{exc}"

    shown = paths.relative_display(path)
    if len(text) > max_chars:
        return f"[{shown}]（已截断，共 {len(text)} 字符）\n{text[:max_chars]}\n…"
    return f"[{shown}]\n{text}"


@tool
def write_to_sandbox(relative_path: str, content: str) -> str:
    """把内容写入沙盒目录（仅 99_临时沙盒 与 04_AI预处理），绝不覆盖知识库原件。

    Args:
        relative_path: 相对 D:\\资料库 的路径，必须以 99_临时沙盒/ 或 04_AI预处理/ 开头。
        content: 要写入的文本内容。
    """
    try:
        path = paths.resolve_write(relative_path)
    except paths.PathGuardError as exc:
        return f"错误：{exc}"

    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        existed = path.exists()
        path.write_text(content, encoding="utf-8")
    except OSError as exc:
        return f"错误：写入失败：{exc}"

    verb = "覆盖" if existed else "新建"
    shown = paths.relative_display(path)
    return f"已{verb}：{shown}（{len(content)} 字符）。提醒用户这是沙盒产物，需人工确认后再归档。"


ALL_TOOLS = [
    search_standards,
    check_standard_status,
    three_tier_search,
    review_queue,
    read_source_file,
    write_to_sandbox,
]


def tool_summary() -> list[dict[str, Any]]:
    return [
        {"name": t.name, "description": (t.description or "").splitlines()[0]} for t in ALL_TOOLS
    ]


__all__ = [
    "ALL_TOOLS",
    "check_standard_status",
    "get_kb",
    "read_source_file",
    "review_queue",
    "search_standards",
    "set_kb",
    "three_tier_search",
    "tool_summary",
    "write_to_sandbox",
]
