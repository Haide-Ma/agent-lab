"""命令行入口。

用法::

    python -m agent.main "帮我算一下 (12+8)*3/2"
    python -m agent.main --interactive          # 多轮对话
    python -m agent.main --check                # 只做离线自检，不调模型
    python -m agent.main --json "问题"          # 输出 JSON，便于脚本消费
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from agent.config import PROJECT_ROOT, configure_logging, get_settings
from agent.graph import build_graph, run_agent


def _offline_check() -> int:
    """不联网的配置与图结构自检。"""
    settings = get_settings()
    print("== 智能体环境自检 ==")
    print(f"项目根目录 : {PROJECT_ROOT}")
    print(f"模型       : {settings.agent_model}")
    print(f"端点       : {settings.deepseek_base_url}")
    print(f"API Key    : {settings.masked_key}")
    print(f"温度       : {settings.agent_temperature}")
    print(f"最大往返   : {settings.agent_max_iterations}")

    # 没有 Key 时用占位模型，这样图结构依然可以被校验（且绝不联网）
    from agent.llm import OfflineStubChatModel

    graph = build_graph(model=None if settings.has_api_key else OfflineStubChatModel())
    nodes = sorted(graph.get_graph().nodes)
    print(f"图节点     : {', '.join(nodes)}")

    from agent.tools import ALL_TOOLS

    print(f"注册工具   : {', '.join(t.name for t in ALL_TOOLS)}")

    if not settings.has_api_key:
        print("\n[注意] 未配置 DEEPSEEK_API_KEY，真实对话不可用（离线测试仍可运行）。")
        return 0
    print("\n[OK] 配置完整，可以调用真实模型。")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="agent", description="LangGraph + DeepSeek 智能体（开发脚手架）"
    )
    parser.add_argument("prompt", nargs="*", help="要问智能体的问题")
    parser.add_argument("--interactive", "-i", action="store_true", help="进入多轮对话模式")
    parser.add_argument("--check", action="store_true", help="离线自检：打印配置与图结构")
    parser.add_argument("--json", action="store_true", help="以 JSON 输出结果")
    parser.add_argument("--max-iterations", type=int, default=None, help="最大工具往返次数")
    args = parser.parse_args(argv)

    if args.check:
        return _offline_check()

    settings = get_settings()
    configure_logging(settings.agent_log_level)

    if args.interactive:
        return _repl(args)

    text = " ".join(args.prompt).strip()
    if not text:
        parser.error("请提供问题，或使用 --interactive / --check")
        return 2

    try:
        answer = run_agent(text, max_iterations=args.max_iterations)
    except Exception as exc:  # noqa: BLE001 - CLI 需要把任何失败转成可读信息
        print(f"[错误] {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps({"prompt": text, "answer": answer}, ensure_ascii=False, indent=2))
    else:
        print(answer)
    return 0


def _repl(args: argparse.Namespace) -> int:
    """最简单的多轮对话循环，用 MemorySaver 保存上下文。"""
    from langgraph.checkpoint.memory import MemorySaver

    saver = MemorySaver()
    graph = build_graph(checkpointer=saver)
    thread_id = "repl"
    print("进入多轮对话（输入 exit / Ctrl+C 退出）")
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
            answer = run_agent(
                line, graph=graph, thread_id=thread_id, max_iterations=args.max_iterations
            )
            print(f"智能体 > {answer}")
        except Exception as exc:  # noqa: BLE001
            print(f"[错误] {type(exc).__name__}: {exc}", file=sys.stderr)


def _print_json(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    raise SystemExit(main())
