"""共享测试夹具。"""

from __future__ import annotations

import os
import shutil
import tempfile
import uuid
from collections.abc import Iterator
from pathlib import Path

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
        "ZC_KB_PATH",
        "ZC_DATA_ROOT",
    ):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def fake_key() -> str:
    return "sk-test-0123456789abcdef0123456789abcdef"


@pytest.fixture
def workdir() -> Iterator[Path]:
    """一个独立的临时工作目录。

    刻意不使用 pytest 的 ``tmp_path``：在有沙箱/权限限制的环境里，
    pytest 自己的临时目录根可能不可写或不可清理，会连带把正常用例判成错误。
    这里自己建目录、自己删，**删除失败也忽略**，不让清理影响测试结果。

    需要指定根目录时设置 ``ZC_TEST_TMP``。
    """
    base = Path(os.getenv("ZC_TEST_TMP") or tempfile.gettempdir())
    path = base / f"zc-test-{uuid.uuid4().hex[:10]}"
    path.mkdir(parents=True, exist_ok=True)
    yield path
    shutil.rmtree(path, ignore_errors=True)
