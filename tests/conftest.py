"""共享测试夹具。"""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """避免开发者本机的环境变量影响断言。"""
    for name in (
        "DEEPSEEK_API_KEY",
        "DEEPSEEK_BASE_URL",
        "AGENT_MODEL",
        "AGENT_TEMPERATURE",
        "AGENT_MAX_ITERATIONS",
    ):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def fake_key() -> str:
    return "sk-test-0123456789abcdef0123456789abcdef"
