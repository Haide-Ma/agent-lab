from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import uuid

import pytest

from platform_app.db import DEFAULT_SCHEME
from platform_app.service import PlatformService


@pytest.fixture
def svc():
    # Use the workspace .tmp directory rather than pytest's tmp_path fixture,
    # because the local Windows sandbox denied access to pytest-created temp dirs.
    root = Path(__file__).resolve().parents[2] / ".tmp" / "platform-tests" / uuid.uuid4().hex
    return PlatformService(root / "data")


def entry(payload: dict, key: str) -> dict | None:
    return next((s for s in payload["steps"] if s["step_key"] == key), None)


def create_payload(**overrides) -> dict:
    scheme = deepcopy(DEFAULT_SCHEME)
    scheme.update(overrides.pop("scheme", {}))
    payload = {
        "name": "滨河示范楼（测试）",
        "description": "pytest 测试项目",
        "scope": "从冻结设计方案到完整实施方案的测试主线",
        "template_ref": "实施方案模板（待提供）",
        "effect_mode": "parallel_in_package",
        "scheme": scheme,
    }
    payload.update(overrides)
    return payload


def make_project(svc: PlatformService, **overrides) -> dict:
    return svc.create_project("u_owner", create_payload(**overrides))


def approve(svc: PlatformService, pid: str, key: str, actor: str = "u_owner", comment: str = "") -> dict:
    detail = svc.get_project(pid)
    step = entry(detail, key)
    assert step is not None, f"step {key} missing"
    gate = step["pending_gate"]
    assert gate is not None, f"step {key} has no pending gate"
    return svc.decide_gate(pid, gate["id"], actor, "approve", comment)


def approve_until_text(svc: PlatformService, pid: str) -> dict:
    svc.start_project(pid, "u_owner")
    approve(svc, pid, "S1_DWG")
    approve(svc, pid, "S2_QTO")
    approve(svc, pid, "S3_COST")
    return approve(svc, pid, "S4_TEXT")
