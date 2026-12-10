"""图的状态定义。"""

from __future__ import annotations

from typing import Annotated

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages
from typing_extensions import TypedDict


class AgentState(TypedDict):
    """智能体状态：只保留对话消息，由 ``add_messages`` 负责追加与去重。"""

    messages: Annotated[list[AnyMessage], add_messages]
