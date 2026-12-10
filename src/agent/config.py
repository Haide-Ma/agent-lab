"""运行配置：全部从环境变量 / .env 读取，便于在本地、CI、容器里用同一套代码。"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# 项目根目录（src/agent/config.py -> src/agent -> src -> 根）
PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """智能体运行参数。

    字段名与 .env 中的大写下划线变量一一对应（大小写不敏感），
    例如 ``deepseek_api_key`` 读取 ``DEEPSEEK_API_KEY``。
    """

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    deepseek_api_key: SecretStr | None = Field(
        default=None, description="DeepSeek API Key；缺失时仍可离线运行测试与图结构校验"
    )
    deepseek_base_url: str = Field(
        default="https://api.deepseek.com", description="OpenAI 兼容端点根地址"
    )
    agent_model: str = Field(default="deepseek-chat", description="模型名")
    agent_temperature: float = Field(default=0.0, ge=0.0, le=2.0, description="采样温度")
    agent_max_iterations: int = Field(
        default=8, ge=1, le=50, description="智能体与工具之间的最大往返次数"
    )
    agent_log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    @field_validator("deepseek_base_url")
    @classmethod
    def _strip_trailing_slash(cls, v: str) -> str:
        return v.rstrip("/")

    @property
    def has_api_key(self) -> bool:
        """是否已配置可用的 API Key。"""
        return bool(self.deepseek_api_key and self.deepseek_api_key.get_secret_value().strip())

    @property
    def masked_key(self) -> str:
        """用于日志打印的脱敏 Key。"""
        if not self.has_api_key:
            return "<未配置>"
        raw = self.deepseek_api_key.get_secret_value()  # type: ignore[union-attr]
        return f"{raw[:6]}…{raw[-4:]}" if len(raw) > 12 else "***"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """进程内单例配置；测试里可用 ``get_settings.cache_clear()`` 强制重读。"""
    load_dotenv(PROJECT_ROOT / ".env", override=False)
    return Settings()


def configure_logging(level: str | None = None) -> None:
    """按配置初始化标准日志；重复调用不会重复添加 handler。"""
    import logging

    resolved = (level or get_settings().agent_log_level).upper()
    root = logging.getLogger("agent")
    root.setLevel(getattr(logging, resolved, logging.INFO))
    if not root.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)-7s %(name)s | %(message)s", "%H:%M:%S")
        )
        root.addHandler(handler)
        root.propagate = False


def env_flag(name: str, default: bool = False) -> bool:
    """读取布尔型环境变量，兼容 1/true/yes/on。"""
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on", "y"}
