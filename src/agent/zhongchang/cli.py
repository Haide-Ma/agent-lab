"""「中昌设计智库」智能体命令行。

用法::

    python -m agent.zhongchang --check                  # 离线自检（不联网、不花钱）
    python -m agent.zhongchang --demo                   # 用内置问题跑一遍检索全链路
    python -m agent.zhongchang --demo "防火分区怎么划分"  # 指定问题跑检索链路
    python -m agent.zhongchang "GB 50016 防火分区怎么划分" # 真实对话（需 DeepSeek Key）
    python -m agent.zhongchang -i                        # 多轮对话

``--demo`` 不调用大模型，只跑「版本核验 → 台账检索 → 三级检索 → 引用组装」，
用来验证数据通路；真实问答请配置 ``DEEPSEEK_API_KEY`` 后直接提问。
"""

from __future__ import annotations

import argparse
import json
import re
import sys

from agent.config import configure_logging, get_settings
from agent.zhongchang import paths
from agent.zhongchang.kb import render_citations
from agent.zhongchang.prompt import SYSTEM_PROMPT
from agent.zhongchang.tools import get_kb, tool_summary

# 演示问题：覆盖「标准号核验」「名称检索」「图集」「过期版本」四类场景
DEMO_QUESTIONS = [
    "GB 50016 里防火分区怎么划分？",
    "高层建筑混凝土结构抗震等级怎么定？",
    "16G101-1 还能用吗？",
    "汽车库的防火分区最大允许面积是多少？",
]

# 标准号 / 图集号识别
_CODE_PATTERN = re.compile(
    r"(?:GB/T|GB|GBT|JGJ|CJJ|JTG|DB\d*)\s*/?\s*\d{2,5}(?:\s*-\s*\d{4})?"
    r"|\d{2}G\d{3}(?:-\d)?"
    r"|DB\s*\d{2}\s*/\s*T?\s*\d{2,4}",
    re.IGNORECASE,
)


def extract_codes(text: str) -> list[str]:
    """从问题里抽出标准号/图集号（去重保序）。"""
    seen: list[str] = []
    for m in _CODE_PATTERN.finditer(text or ""):
        code = re.sub(r"\s+", "", m.group(0)).upper()
        if code not in seen:
            seen.append(code)
    return seen


def _hint_profession(text: str) -> str:
    """粗粒度判断专业，仅用于演示时缩小结构化过滤范围。"""
    mapping = {
        "结构": ("结构", "抗震", "混凝土", "钢筋", "梁", "板", "柱", "基础"),
        "消防": ("防火", "消防", "疏散", "喷淋", "火灾"),
        "建筑": ("建筑", "层高", "楼梯", "无障碍", "面积"),
        "给排水": ("给水", "排水", "水管", "节水"),
        "暖通": ("通风", "空调", "采暖", "暖通"),
        "电气": ("电气", "照明", "配电", "智能化"),
        "概算": ("概算", "造价", "定额", "取费"),
    }
    for prof, kws in mapping.items():
        if any(k in (text or "") for k in kws):
            return prof
    return ""


def run_demo(question: str) -> str:
    """离线跑一遍检索链路并组装引用，不调用大模型。"""
    kb = get_kb()
    prof = _hint_profession(question)
    codes = extract_codes(question)
    out: list[str] = [f"【问题】{question}"]

    # 第 1 步：标准号版本核验（只对问题里出现的编号做）
    out.append("\n【第 1 步：版本核验】")
    replacements: list[str] = []
    if codes:
        for code in codes:
            r = kb.check_standard_status(code)
            out.append(f"· {code} → {r['verdict']}")
            for c in r["current"]:
                out.append(f"    现行：{c.render(1)}")
            for c in r["deprecated"]:
                out.append(f"    废止：{c.render(1)}")
                if c.replaced_by:
                    replacements.append(c.replaced_by)
        if replacements:
            out.append(f"  → 已废止的编号会自动改查替代标准：{', '.join(replacements)}")
    else:
        out.append("· 问题里没有识别到标准号/图集号，改用专业/名称检索。")

    # 第 2 步：台账检索（原编号 + 替代编号；都没有就给专业兜底）
    out.append("\n【第 2 步：规范台账检索（仅现行有效）】")
    found = []
    seen_codes: set[str] = set()
    for term in [*codes, *replacements]:
        for c in kb.search_standards(term, profession=prof or None, limit=4):
            if c.code not in seen_codes:
                seen_codes.add(c.code)
                found.append(c)
    if not found:
        # 名称兜底：先整句，再按 2-gram 相关度排序（整句通常命中不了）
        for c in kb.search_standards(question, profession=prof or None, limit=4):
            if c.code not in seen_codes:
                seen_codes.add(c.code)
                found.append(c)
        if not found:
            ranked = kb.rank_standards(question, profession=prof or None, limit=4)
            for c in ranked:
                if c.code not in seen_codes:
                    seen_codes.add(c.code)
                    found.append(c)
            if found:
                out.append("· 未按整句命中，按名称相关度排序：")
    if not found and prof:
        for c in kb.search_standards(profession=prof, limit=4):
            if c.code not in seen_codes:
                seen_codes.add(c.code)
                found.append(c)
        if found:
            out.append(f"· 相关度都不高，按专业「{prof}」列出相关现行标准：")
    out.append(render_citations(found) if found else "· 无命中")

    # 第 3 步：三级检索已有资料
    out.append("\n【第 3 步：三级检索（结构化 → 关键词 → 语义）】")
    hits = kb.three_tier_search(question, profession=prof or None, limit=4)
    if hits:
        out.append(render_citations(hits))
    else:
        out.append("· 库内暂无资料命中（当前库 docs/entries 为空，需先在桌面版「资料投喂」导入）。")

    # 第 4 步：组装可用引用
    out.append("\n【第 4 步：可用引用清单】")
    citations = list(found) + list(hits)
    if citations:
        out.append(render_citations(citations))
        out.append("\n（以上引用均由工具产出，模型回答时应直接引用，不得改写标准号与页码。）")
    else:
        out.append("· 无可用引用：正确做法是回答「资料不足」，而不是凭记忆作答。")

    return "\n".join(out)


def run_check() -> int:
    """离线自检：环境、知识库、工具、提示词。"""
    settings = get_settings()
    kb = get_kb()
    counts = kb.counts()

    print("== 中昌设计智库智能体 · 离线自检 ==")
    print(f"数据根目录 : {paths.DATA_ROOT}")
    print(f"可写沙盒   : {', '.join(paths.WRITE_SUBDIRS)}")
    print(f"知识库     : {kb.path}")
    print(f"  资料 docs      : {counts['docs']}")
    print(f"  条文 entries   : {counts['entries']}")
    print(f"  标准 standards : {counts['standards']}")
    print(f"  审核 review    : {counts['review_items']}")
    print(f"模型       : {settings.agent_model}（Key：{settings.masked_key}）")
    print(f"提示词长度 : {len(SYSTEM_PROMPT)} 字符")

    print("\n注册工具：")
    for t in tool_summary():
        print(f"  - {t['name']:22} {t['description'][:52]}")

    print("\n台账抽样（现行有效 · 消防）：")
    sample = kb.search_standards(profession="消防", limit=3)
    for i, c in enumerate(sample, start=1):
        print("  " + c.render(i))

    print("\n版本核验抽样：16G101-1")
    r = kb.check_standard_status("16G101-1")
    print(f"  结论：{r['verdict']}")
    for c in r["current"]:
        print(f"    现行：{c.code}")
    for c in r["deprecated"]:
        print(f"    废止：{c.code} → 替代 {c.replaced_by}")

    if settings.has_api_key:
        print("\n[OK] 已配置 API Key，可直接提问。")
    else:
        print("\n[注意] 未配置 DEEPSEEK_API_KEY，真实对话不可用；--check 与 --demo 仍可运行。")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="zc", description="中昌设计智库智能体（工程设计资料检索）"
    )
    parser.add_argument("question", nargs="*", help="要问的问题")
    parser.add_argument("--check", action="store_true", help="离线自检")
    parser.add_argument("--demo", nargs="?", const="", metavar="问题", help="离线跑检索链路")
    parser.add_argument("--json", action="store_true", help="JSON 输出")
    parser.add_argument("-i", "--interactive", action="store_true", help="多轮对话")
    args = parser.parse_args(argv)

    settings = get_settings()
    configure_logging(settings.agent_log_level)

    if args.check:
        return run_check()

    if args.demo is not None:
        questions = [args.demo] if args.demo else DEMO_QUESTIONS
        for q in questions:
            if len(questions) > 1:
                print("=" * 72)
            print(run_demo(q))
            print()
        return 0

    if args.interactive:
        return _repl()

    text = " ".join(args.question).strip()
    if not text:
        parser.error("请提供问题，或使用 --check / --demo / -i")
        return 2

    from agent.zhongchang.graph import ask

    try:
        answer = ask(text)
    except Exception as exc:  # noqa: BLE001 - CLI 需要把失败转成可读信息
        print(f"[错误] {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps({"question": text, "answer": answer}, ensure_ascii=False, indent=2))
    else:
        print(answer)
    return 0


def _repl() -> int:
    from langgraph.checkpoint.memory import MemorySaver

    from agent.zhongchang.graph import ask, build_zhongchang_graph

    saver = MemorySaver()
    graph = build_zhongchang_graph(checkpointer=saver)
    print("进入中昌智库多轮对话（exit 退出）")
    while True:
        try:
            line = input("\n你 > ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n已退出。")
            return 0
        if line.lower() in {"exit", "quit", ":q"}:
            print("已退出。")
            return 0
        if not line:
            continue
        try:
            print(f"智库 > {ask(line, graph=graph, thread_id='zc-repl')}")
        except Exception as exc:  # noqa: BLE001
            print(f"[错误] {type(exc).__name__}: {exc}", file=sys.stderr)


if __name__ == "__main__":
    raise SystemExit(main())
