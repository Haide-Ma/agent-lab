"""LangGraph 图组装：一个「模型 ↔ 工具」循环的 ReAct 智能体。

图结构::

    START ──► agent ──┬──► tools ──┐
              ▲       │            │
              └───────┴──► END ◄───┘

* ``agent``  调用模型，模型可能返回工具调用请求；
* ``tools``  执行工具，把结果作为 ToolMessage 回填；
* 路由由 ``tools_condition`` 决定：有 tool_calls 就去 tools，否则直接结束。
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, SystemMessage
from langchain_core.tools import BaseTool
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from agent.config import Settings, configure_logging, get_settings
from agent.llm import build_chat_model
from agent.state import AgentState
from agent.tools import ALL_TOOLS

SYSTEM_PROMPT = """你是一个严谨、务实的中文智能体助手。

工作方式：
1. 需要精确计算、当前时间、文本统计或读取项目文件时，必须调用对应工具，不要凭记忆猜测。
2. 工具返回错误时，先用更合理的参数重试一次；仍失败则如实说明原因，不要编造结果。
3. 回答用简洁的中文，先给结论，再给必要的依据。
4. 不确定的信息要明确标注"不确定"，绝不虚构事实、链接或文件内容。
"""


def build_graph(
    model: BaseChatModel | None = None,
    tools: Sequence[BaseTool] | None = None,
    *,
    settings: Settings | None = None,
    checkpointer: BaseCheckpointSaver | None = None,
    system_prompt: str | None = None,
) -> CompiledStateGraph:
    """组装并编译智能体图。

    Args:
        model: 聊天模型；默认按配置创建 DeepSeek 模型。
        tools: 可用工具；默认使用 ``agent.tools.ALL_TOOLS``。
        settings: 配置对象。
        checkpointer: 会话持久化后端（如 ``MemorySaver``），用于多轮对话。
        system_prompt: 系统提示词；默认用通用助手提示，中昌智库等专有角色可覆盖。

    Returns:
        已编译、可直接 ``invoke`` / ``stream`` 的图。
    """
    s = settings or get_settings()
    configure_logging(s.agent_log_level)

    prompt_text = system_prompt or SYSTEM_PROMPT
    model = model or build_chat_model(s)
    tool_list = list(ALL_TOOLS if tools is None else tools)
    model_with_tools = model.bind_tools(tool_list) if tool_list else model

    def call_model(state: AgentState) -> dict[str, Any]:
        messages = [SystemMessage(content=prompt_text), *state["messages"]]
        response = model_with_tools.invoke(messages)
        return {"messages": [response]}

    builder = StateGraph(AgentState)
    builder.add_node("agent", call_model)

    if tool_list:
        builder.add_node("tools", ToolNode(tool_list))
        builder.add_edge(START, "agent")
        builder.add_conditional_edges("agent", tools_condition, {"tools": "tools", END: END})
        builder.add_edge("tools", "agent")
    else:
        builder.add_edge(START, "agent")
        builder.add_edge("agent", END)

    return builder.compile(checkpointer=checkpointer)


def run_agent(
    prompt: str,
    *,
    graph: CompiledStateGraph | None = None,
    thread_id: str | None = None,
    max_iterations: int | None = None,
) -> str:
    """跑一轮对话，返回最终回复文本。

    Args:
        prompt: 用户输入。
        graph: 复用的已编译图；为空时新建。
        thread_id: 多轮对话的会话 ID（需要 checkpointer 才有意义）。
        max_iterations: 智能体↔工具最大往返次数，超限由 LangGraph 抛错。
    """
    from langchain_core.messages import HumanMessage

    s = get_settings()
    g = graph or build_graph(settings=s)
    limit = max_iterations or s.agent_max_iterations
    config: dict[str, Any] = {"recursion_limit": max(2 * limit, 4)}
    if thread_id:
        config["configurable"] = {"thread_id": thread_id}

    result = g.invoke({"messages": [HumanMessage(content=prompt)]}, config=config)
    messages = result["messages"]

    for msg in reversed(messages):
        if isinstance(msg, AIMessage) and not getattr(msg, "tool_calls", None):
            return _as_text(msg.content)
    return _as_text(messages[-1].content) if messages else ""


def _as_text(content: Any) -> str:
    """把模型返回的 content（可能是字符串或内容块列表）统一成纯文本。"""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict):
                parts.append(str(block.get("text", "")))
        return "".join(parts).strip()
    return str(content)
