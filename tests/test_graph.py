"""智能体图测试：用脚本化假模型驱动，不消耗任何 API 额度。"""

from __future__ import annotations

from typing import Any

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import PrivateAttr

from agent.config import Settings
from agent.graph import SYSTEM_PROMPT, _as_text, build_graph, run_agent
from agent.llm import MissingApiKeyError, build_chat_model, settings_temperature
from agent.tools import ALL_TOOLS


class StubChatModel(BaseChatModel):
    """按脚本依次返回预设消息；记录每次收到的消息以便断言。"""

    scripted: list[AIMessage]
    seen: list[list[AnyMessage]] = []
    _cursor: int = PrivateAttr(default=0)

    @property
    def _llm_type(self) -> str:
        return "stub-chat-model"

    def bind_tools(self, tools, **kwargs):  # noqa: ANN001, ANN201
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:  # noqa: ANN001
        self.seen.append(list(messages))
        idx = min(self._cursor, len(self.scripted) - 1)
        self._cursor += 1
        return ChatResult(generations=[ChatGeneration(message=self.scripted[idx])])


def _settings(**overrides) -> Settings:
    return Settings(_env_file=None, **overrides)


def _tool_call(name: str, args: dict[str, Any], call_id: str = "call_1") -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": call_id}])


def test_graph_compiles_with_expected_nodes():
    model = StubChatModel(scripted=[AIMessage(content="ok")])
    graph = build_graph(model=model, settings=_settings())
    nodes = set(graph.get_graph().nodes)
    assert {"__start__", "agent", "tools", "__end__"} <= nodes


def test_single_turn_without_tools():
    model = StubChatModel(scripted=[AIMessage(content="你好，我是智能体。")])
    graph = build_graph(model=model, settings=_settings())
    answer = run_agent("你好", graph=graph)
    assert answer == "你好，我是智能体。"
    # 第一次调用应带上系统提示
    assert isinstance(model.seen[0][0], SystemMessage)
    assert model.seen[0][0].content == SYSTEM_PROMPT


def test_tool_call_loop_executes_tool_and_returns_final_answer():
    model = StubChatModel(
        scripted=[
            _tool_call("calculate", {"expression": "(12 + 8) * 3 / 2"}),
            AIMessage(content="计算结果是 30。"),
        ]
    )
    graph = build_graph(model=model, settings=_settings())
    result = graph.invoke({"messages": [HumanMessage(content="帮我算 (12+8)*3/2")]})

    messages = result["messages"]
    tool_messages = [m for m in messages if isinstance(m, ToolMessage)]
    assert len(tool_messages) == 1
    assert "= 30" in tool_messages[0].content
    assert messages[-1].content == "计算结果是 30。"
    # 模型应被调用两次：先决定用工具，后给出最终答案
    assert len(model.seen) == 2
    # 第二次调用时，模型能看到工具结果
    assert any(isinstance(m, ToolMessage) for m in model.seen[1])


def test_unknown_tool_is_handled_gracefully():
    model = StubChatModel(
        scripted=[
            _tool_call("not_a_real_tool", {}, "call_x"),
            AIMessage(content="抱歉，没有这个工具。"),
        ]
    )
    graph = build_graph(model=model, settings=_settings())
    result = graph.invoke({"messages": [HumanMessage(content="用不存在的工具")]})
    assert result["messages"][-1].content == "抱歉，没有这个工具。"


def test_graph_without_tools_goes_straight_to_end():
    model = StubChatModel(scripted=[AIMessage(content="没有工具也能回答。")])
    graph = build_graph(model=model, tools=[], settings=_settings())
    assert "tools" not in graph.get_graph().nodes
    result = graph.invoke({"messages": [HumanMessage(content="hi")]})
    assert result["messages"][-1].content == "没有工具也能回答。"


def test_recursion_limit_guards_runaway_loops():
    """模型一直要求调用工具时，应由 recursion_limit 兜底中断。"""
    loop = [_tool_call("calculate", {"expression": "1+1"}, f"call_{i}") for i in range(30)]
    model = StubChatModel(scripted=loop)
    graph = build_graph(model=model, settings=_settings())
    with pytest.raises(Exception) as excinfo:
        run_agent("死循环测试", graph=graph, max_iterations=2)
    assert "recursion" in str(excinfo.value).lower() or "limit" in str(excinfo.value).lower()


def test_build_chat_model_requires_key():
    with pytest.raises(MissingApiKeyError):
        build_chat_model(_settings())


def test_build_chat_model_uses_config(fake_key: str):
    s = _settings(deepseek_api_key=fake_key, agent_model="deepseek-reasoner", agent_temperature=0.3)
    model = build_chat_model(s)
    assert model.model_name == "deepseek-reasoner"
    assert model.temperature == pytest.approx(0.3)
    assert str(model.openai_api_base).startswith("https://api.deepseek.com")


def test_temperature_override():
    s = _settings(agent_temperature=0.1)
    assert settings_temperature(s, None) == pytest.approx(0.1)
    assert settings_temperature(s, 0.9) == pytest.approx(0.9)


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        ("纯文本", "纯文本"),
        ([{"type": "text", "text": "块一"}, {"type": "text", "text": "块二"}], "块一块二"),
        (["a", "b"], "ab"),
        (123, "123"),
    ],
)
def test_as_text_normalizes_content(content: Any, expected: str):
    assert _as_text(content) == expected


def test_all_tools_are_registered():
    names = {t.name for t in ALL_TOOLS}
    assert names == {"get_current_time", "calculate", "text_stats", "read_project_file"}
