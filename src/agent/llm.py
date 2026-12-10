"""模型工厂：把配置翻译成 LangChain 的聊天模型。

DeepSeek 提供 OpenAI 兼容接口，因此直接复用 ``ChatOpenAI``，
只需要改 ``base_url`` 与模型名，就能和 OpenAI SDK 生态完全打通。
"""

from __future__ import annotations

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_openai import ChatOpenAI

from agent.config import Settings, get_settings


class MissingApiKeyError(RuntimeError):
    """没有配置 API Key 却尝试创建真实模型时抛出。"""


class OfflineStubChatModel(BaseChatModel):
    """占位模型：用于在没有 API Key 时校验图结构，不会发起任何网络请求。"""

    @property
    def _llm_type(self) -> str:
        return "offline-stub"

    def bind_tools(self, tools, **kwargs):  # noqa: ANN001, ANN201
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:  # noqa: ANN001
        return ChatResult(
            generations=[
                ChatGeneration(message=AIMessage(content="（离线占位模型，未调用真实模型）"))
            ]
        )


def build_chat_model(
    settings: Settings | None = None,
    *,
    temperature: float | None = None,
    streaming: bool = False,
) -> BaseChatModel:
    """按配置创建 DeepSeek 聊天模型。

    Args:
        settings: 配置对象；默认使用进程内单例。
        temperature: 覆盖配置里的温度。
        streaming: 是否以流式返回。

    Raises:
        MissingApiKeyError: 未配置 ``DEEPSEEK_API_KEY``。
    """
    s = settings or get_settings()
    if not s.has_api_key:
        raise MissingApiKeyError(
            "未配置 DEEPSEEK_API_KEY。请复制 .env.example 为 .env 并填入密钥，"
            "或在环境变量中设置后重试。"
        )

    return ChatOpenAI(
        model=s.agent_model,
        base_url=s.deepseek_base_url,
        api_key=s.deepseek_api_key.get_secret_value(),  # type: ignore[union-attr]
        temperature=settings_temperature(s, temperature),
        streaming=streaming,
        timeout=60,
        max_retries=2,
    )


def settings_temperature(settings: Settings, override: float | None) -> float:
    """温度覆盖逻辑单独提取，方便单测。"""
    return settings.agent_temperature if override is None else override
