"""配置层测试：不联网、不读真实 .env。"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from agent.config import Settings, env_flag


def _settings(**overrides):
    return Settings(_env_file=None, **overrides)


def test_defaults_are_sane():
    s = _settings()
    assert s.agent_model == "deepseek-chat"
    assert s.deepseek_base_url == "https://api.deepseek.com"
    assert s.agent_temperature == 0.0
    assert s.agent_max_iterations == 8
    assert s.has_api_key is False


def test_api_key_presence_and_masking(fake_key):
    s = _settings(deepseek_api_key=fake_key)
    assert s.has_api_key is True
    masked = s.masked_key
    assert masked.startswith("sk-tes")
    assert masked.endswith(fake_key[-4:])
    assert fake_key not in masked


def test_blank_api_key_is_treated_as_missing():
    s = _settings(deepseek_api_key="   ")
    assert s.has_api_key is False
    assert s.masked_key == "<未配置>"


def test_base_url_trailing_slash_is_stripped():
    assert _settings(deepseek_base_url="https://example.com/v1/").deepseek_base_url == (
        "https://example.com/v1"
    )


def test_temperature_out_of_range_rejected():
    with pytest.raises(ValidationError):
        _settings(agent_temperature=3.0)


def test_max_iterations_must_be_positive():
    with pytest.raises(ValidationError):
        _settings(agent_max_iterations=0)


def test_env_var_overrides(monkeypatch: pytest.MonkeyPatch, fake_key: str):
    monkeypatch.setenv("DEEPSEEK_API_KEY", fake_key)
    monkeypatch.setenv("AGENT_MODEL", "deepseek-reasoner")
    s = _settings()
    assert s.agent_model == "deepseek-reasoner"
    assert s.has_api_key is True


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1", True),
        ("true", True),
        ("YES", True),
        ("on", True),
        ("0", False),
        ("no", False),
        ("", False),
    ],
)
def test_env_flag_parsing(monkeypatch: pytest.MonkeyPatch, raw: str, expected: bool):
    monkeypatch.setenv("SOME_FLAG", raw)
    assert env_flag("SOME_FLAG") is expected


def test_env_flag_default(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("ABSENT_FLAG", raising=False)
    assert env_flag("ABSENT_FLAG") is False
    assert env_flag("ABSENT_FLAG", default=True) is True
