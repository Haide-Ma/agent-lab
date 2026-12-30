from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest

from platform_app.service import ServiceError
from .conftest import approve, approve_until_text, entry, make_project


def _artifact_file(svc, art: dict) -> Path:
    return svc.data_dir / art["file_path"]


def test_parallel_happy_path_creates_manifest_and_delivers(svc):
    detail = make_project(svc)
    pid = detail["project"]["id"]
    assert detail["action"]["kind"] == "confirm_kickoff"

    detail = svc.start_project(pid, "u_owner")
    assert detail["project"]["status"] == "active"
    s1 = entry(detail, "S1_DWG")
    assert s1["status"] == "waiting_gate"
    assert s1["pending_gate"]["gate_code"] == "G-DWG"
    assert entry(detail, "S2_QTO") is None
    assert entry(detail, "ER_RENDER") is None
    assert len(s1["reviews"]) == 6
    assert all(r["verdict"] == "pass" for r in s1["reviews"])
    assert detail["kickoff"]["status"] == "confirmed"

    detail = approve(svc, pid, "S1_DWG")
    assert entry(detail, "S1_DWG")["status"] == "approved"
    assert entry(detail, "S1_DWG")["artifact"]["status"] == "approved"
    assert entry(detail, "S2_QTO")["status"] == "waiting_gate"
    assert entry(detail, "ER_RENDER")["status"] == "waiting_gate"
    assert entry(detail, "S3_COST") is None

    detail = approve(svc, pid, "S2_QTO")
    assert entry(detail, "S3_COST")["status"] == "waiting_gate"
    detail = approve(svc, pid, "S3_COST")
    assert entry(detail, "S4_TEXT")["status"] == "waiting_gate"
    detail = approve(svc, pid, "S4_TEXT")
    # mainline does not wait at QTO/COST/TEXT, but the parallel-in-package effect join is now pending.
    assert entry(detail, "S5_PACKAGE") is None
    assert detail["run"]["status"] == "waiting_dependency"
    assert entry(detail, "ER_RENDER")["status"] == "waiting_gate"

    detail = approve(svc, pid, "ER_RENDER")
    s5 = entry(detail, "S5_PACKAGE")
    assert s5["status"] == "waiting_gate"
    assert s5["pending_gate"]["gate_code"] == "G-FINAL"
    detail = approve(svc, pid, "S5_PACKAGE")
    assert detail["project"]["status"] == "delivered"
    assert detail["run"]["status"] == "delivered"
    assert entry(detail, "S5_PACKAGE")["status"] == "approved"
    assert detail["action"]["kind"] == "delivered"

    package = entry(detail, "S5_PACKAGE")["artifact"]
    with zipfile.ZipFile(_artifact_file(svc, package)) as zf:
        names = zf.namelist()
        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
    assert any(name.startswith("S1_DWG_") for name in names)
    assert any(name.startswith("S2_QTO_") for name in names)
    assert any(name.startswith("S3_COST_") for name in names)
    assert any(name.startswith("S4_TEXT_") for name in names)
    assert any(name.startswith("ER_RENDER_") for name in names)
    assert manifest["effect"]["inclusion"] == "included"
    assert manifest["template_pending"] is True
    assert len(manifest["artifacts"]) == 5
    assert all(a["sha256"] for a in manifest["artifacts"])
    assert all(a["approval"]["signer_name"] for a in manifest["artifacts"])


def test_separate_effect_does_not_block_mainline_delivery(svc):
    detail = make_project(svc, effect_mode="separate_deliverable")
    pid = detail["project"]["id"]
    detail = approve_until_text(svc, pid)
    s5 = entry(detail, "S5_PACKAGE")
    assert s5 and s5["pending_gate"]["gate_code"] == "G-FINAL"
    assert entry(detail, "ER_RENDER")["status"] == "waiting_gate"
    detail = approve(svc, pid, "S5_PACKAGE")
    assert detail["project"]["status"] == "delivered"
    assert entry(detail, "ER_RENDER")["status"] == "waiting_gate"
    package = entry(detail, "S5_PACKAGE")["artifact"]
    with zipfile.ZipFile(_artifact_file(svc, package)) as zf:
        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        names = zf.namelist()
    assert manifest["effect"]["inclusion"] == "separate_deliverable"
    assert not any(name.startswith("ER_RENDER_") for name in names)
    # Effect branch can still be approved independently after mainline delivery.
    detail = approve(svc, pid, "ER_RENDER")
    assert detail["project"]["status"] == "delivered"
    assert entry(detail, "ER_RENDER")["status"] == "approved"


def test_disabled_effect_is_recorded_as_skipped(svc):
    detail = make_project(svc, effect_mode="disabled")
    pid = detail["project"]["id"]
    detail = approve_until_text(svc, pid)
    assert entry(detail, "ER_RENDER") is None
    assert entry(detail, "S5_PACKAGE")["status"] == "waiting_gate"
    detail = approve(svc, pid, "S5_PACKAGE")
    package = entry(detail, "S5_PACKAGE")["artifact"]
    with zipfile.ZipFile(_artifact_file(svc, package)) as zf:
        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
    assert manifest["effect"]["inclusion"] == "disabled"
    assert manifest["effect"]["skipped"] is True


def test_incomplete_construction_drawings_block_downstream_until_demo_repair(svc):
    detail = make_project(
        svc,
        scheme={"gaps": ["结构计算书缺失", "给排水系统图缺失"]},
        effect_mode="disabled",
    )
    pid = detail["project"]["id"]
    detail = svc.start_project(pid, "u_owner")
    s1 = entry(detail, "S1_DWG")
    assert s1["status"] == "blocked"
    assert s1["pending_gate"] is None
    assert s1["blocked_reason"] and "结构计算书缺失" in s1["blocked_reason"]
    assert detail["gates"] == []
    assert entry(detail, "S2_QTO") is None
    assert any(r["verdict"] == "rework" for r in s1["reviews"])
    assert detail["action"]["kind"] == "blocked"

    # In the demo, a regeneration after a blocked S1 simulates completing the missing drawings.
    detail = svc.regenerate_step(pid, s1["id"], "u_owner")
    s1b = entry(detail, "S1_DWG")
    assert s1b["attempt_no"] == 2
    assert s1b["status"] == "waiting_gate"
    assert s1b["artifact"]["version"] == 2
    assert s1b["artifact"]["data"]["complete"] is True
    assert s1b["pending_gate"]["gate_code"] == "G-DWG"
    assert all(r["verdict"] == "pass" for r in s1b["reviews"])
    # Old artifact/review remain traceable.
    assert len([a for a in detail["artifacts"] if a["step_key"] == "S1_DWG"]) == 2
    detail = approve(svc, pid, "S1_DWG")
    assert entry(detail, "S2_QTO")["status"] == "waiting_gate"


def test_change_request_creates_new_version_and_stops_downstream(svc):
    detail = make_project(svc, effect_mode="disabled")
    pid = detail["project"]["id"]
    detail = svc.start_project(pid, "u_owner")
    detail = approve(svc, pid, "S1_DWG")
    s2 = entry(detail, "S2_QTO")
    assert s2["artifact"]["version"] == 1
    detail = svc.decide_gate(pid, s2["pending_gate"]["id"], "u_owner", "changes_requested", "工程量计算书的规则说明需补充")
    s2 = entry(detail, "S2_QTO")
    assert s2["status"] == "changes_requested"
    assert s2["pending_gate"] is None
    assert s2["last_gate"]["status"] == "changes_requested"
    assert s2["artifact"]["status"] == "superseded"
    assert entry(detail, "S3_COST") is None
    assert detail["action"]["kind"] == "regenerate"

    with pytest.raises(ServiceError) as exc:
        svc.decide_gate(pid, s2["last_gate"]["id"], "u_owner", "approve", "")
    assert exc.value.code == "gate_closed"

    detail = svc.regenerate_step(pid, s2["id"], "u_owner")
    s2 = entry(detail, "S2_QTO")
    assert s2["status"] == "waiting_gate"
    assert s2["attempt_no"] == 2
    assert s2["artifact"]["version"] == 2
    assert s2["pending_gate"]["gate_code"] == "G-QTO"
    assert len([a for a in detail["artifacts"] if a["step_key"] == "S2_QTO"]) == 2


def test_final_rework_invalidates_downstream_and_rebuilds_all_affected_versions(svc):
    detail = make_project(svc, effect_mode="disabled")
    pid = detail["project"]["id"]
    detail = approve_until_text(svc, pid)
    s5 = entry(detail, "S5_PACKAGE")
    detail = svc.decide_gate(pid, s5["pending_gate"]["id"], "u_owner", "changes_requested", "造价成果需重新计量并更新文本", target_step="S2_QTO")
    assert entry(detail, "S1_DWG")["status"] == "approved"
    assert entry(detail, "S2_QTO")["status"] == "changes_requested"
    assert entry(detail, "S3_COST")["status"] == "invalidated"
    assert entry(detail, "S4_TEXT")["status"] == "invalidated"
    assert entry(detail, "S5_PACKAGE")["status"] == "invalidated"
    assert entry(detail, "S3_COST")["artifact"]["status"] == "invalidated"
    assert detail["run"]["status"] == "changes_requested"
    assert any(g["gate_code"] == "G-FINAL" and g["status"] == "changes_requested" and g["target_step"] == "S2_QTO" for g in detail["gates"])
    assert detail["action"] == {"kind": "regenerate", "step_id": entry(detail, "S2_QTO")["id"]}

    # Wrong role cannot regenerate a QTO gate stage.
    with pytest.raises(ServiceError) as exc:
        svc.regenerate_step(pid, entry(detail, "S2_QTO")["id"], "u_cost")
    assert exc.value.code == "forbidden"

    detail = svc.regenerate_step(pid, entry(detail, "S2_QTO")["id"], "u_owner")
    s2 = entry(detail, "S2_QTO")
    assert s2["attempt_no"] == 2 and s2["status"] == "waiting_gate"
    assert s2["artifact"]["data"]["feedback_note"].strip()  # final-gate feedback flows into the new demo artifact
    detail = approve(svc, pid, "S2_QTO")
    s3 = entry(detail, "S3_COST")
    assert s3["status"] == "waiting_gate" and s3["attempt_no"] == 2
    detail = approve(svc, pid, "S3_COST")
    s4 = entry(detail, "S4_TEXT")
    assert s4["status"] == "waiting_gate" and s4["attempt_no"] == 2
    detail = approve(svc, pid, "S4_TEXT")
    s5 = entry(detail, "S5_PACKAGE")
    assert s5["status"] == "waiting_gate" and s5["attempt_no"] == 2
    detail = approve(svc, pid, "S5_PACKAGE")
    assert detail["run"]["status"] == "delivered"
    package = entry(detail, "S5_PACKAGE")["artifact"]
    with zipfile.ZipFile(_artifact_file(svc, package)) as zf:
        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
    versions = {a["step_key"]: a["version"] for a in manifest["artifacts"]}
    assert versions == {"S1_DWG": 1, "S2_QTO": 2, "S3_COST": 2, "S4_TEXT": 2}
    # S1 was never invalidated; S2-S5 created second versions.
    assert entry(detail, "S1_DWG")["attempt_no"] == 1


def test_final_rework_to_drawing_invalidates_effect_and_regenerates_both_branches(svc):
    detail = make_project(svc)
    pid = detail["project"]["id"]
    svc.start_project(pid, "u_owner")
    approve(svc, pid, "S1_DWG")
    approve(svc, pid, "ER_RENDER")
    approve(svc, pid, "S2_QTO")
    approve(svc, pid, "S3_COST")
    detail = approve(svc, pid, "S4_TEXT")
    s5 = entry(detail, "S5_PACKAGE")
    assert s5["pending_gate"]["gate_code"] == "G-FINAL"
    detail = svc.decide_gate(
        pid, s5["pending_gate"]["id"], "u_owner", "changes_requested",
        "施工图需补充深化，重新走完整主线", target_step="S1_DWG",
    )
    assert entry(detail, "S1_DWG")["status"] == "changes_requested"
    assert entry(detail, "S2_QTO")["status"] == "invalidated"
    assert entry(detail, "S3_COST")["status"] == "invalidated"
    assert entry(detail, "S4_TEXT")["status"] == "invalidated"
    assert entry(detail, "S5_PACKAGE")["status"] == "invalidated"
    assert entry(detail, "ER_RENDER")["status"] == "invalidated"
    assert detail["run"]["status"] == "changes_requested"
    detail = svc.regenerate_step(pid, entry(detail, "S1_DWG")["id"], "u_owner")
    s1 = entry(detail, "S1_DWG")
    assert s1["attempt_no"] == 2 and s1["status"] == "waiting_gate"
    assert s1["pending_gate"]["gate_code"] == "G-DWG"
    detail = approve(svc, pid, "S1_DWG")
    effect = entry(detail, "ER_RENDER")
    s2 = entry(detail, "S2_QTO")
    assert effect["status"] == "waiting_gate" and effect["attempt_no"] == 2
    assert s2["status"] == "waiting_gate" and s2["attempt_no"] == 2
    assert entry(detail, "S3_COST")["status"] == "invalidated"
