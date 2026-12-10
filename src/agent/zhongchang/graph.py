"""「中昌设计智库」智能体的图组装。

复用通用骨架 ``agent.graph.build_graph``，只替换两样东西：
* 系统提示词（角色 + 铁律 + 三级检索 + 回答骨架）
* 工具集（只读知识库检索 + 沙盒写入）
"""

from __future__ import annotations

from collections.abc import Sequence

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.tools import BaseTool
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph.state import CompiledStateGraph

from agent.config import Settings
from agent.graph import build_graph as _build_graph
from agent.graph import run_agent
from agent.zhongchang.prompt import SYSTEM_PROMPT
from agent.zhongchang.tools import ALL_TOOLS


def build_zhongchang_graph(
    model: BaseChatModel | None = None,
    tools: Sequence[BaseTool] | None = None,
    *,
    settings: Settings | None = None,
    checkpointer: BaseCheckpointSaver | None = None,
) -> CompiledStateGraph:
    """组装「中昌设计智库」智能体。"""
    return _build_graph(
        model=model,
        tools=ALL_TOOLS if tools is None else tools,
        settings=settings,
        checkpointer=checkpointer,
        system_prompt=SYSTEM_PROMPT,
    )


def ask(
    question: str,
    *,
    graph: CompiledStateGraph | None = None,
    thread_id: str | None = None,
    max_iterations: int | None = None,
) -> str:
    """问一句，返回最终回答。"""
    g = graph or build_zhongchang_graph()
    return run_agent(question, graph=g, thread_id=thread_id, max_iterations=max_iterations)


__all__ = ["SYSTEM_PROMPT", "ask", "build_zhongchang_graph"]
