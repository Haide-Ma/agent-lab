from __future__ import annotations

import pytest

from platform_app.service import ServiceError
from .conftest import create_payload, entry, make_project


def test_gate_role_enforcement_and_closed_gate_protection(svc):
    detail = make_project(svc)
    pid = detail["project"]["id"]
    detail = svc.start_project(pid, "u_owner")
    gate = entry(detail, "S1_DWG")["pending_gate"]
    with pytest.raises(ServiceError) as exc:
        svc.decide_gate(pid, gate["id"], "u_cost", "approve", "")
    assert exc.value.code == "forbidden"
    assert entry(svc.get_project(pid), "S1_DWG")["status"] == "waiting_gate"

    detail = svc.decide_gate(pid, gate["id"], "u_reviewer", "approve", "施工图完整性校审通过（测试）")
    assert entry(detail, "S1_DWG")["status"] == "approved"
    with pytest.raises(ServiceError) as exc:
        svc.decide_gate(pid, gate["id"], "u_owner", "approve", "")
    assert exc.value.code == "gate_closed"
    with pytest.raises(ServiceError) as exc:
        svc.decide_gate(pid, gate["id"], "u_owner", "changes_requested", "")
    assert exc.value.code == "gate_closed"


def test_change_request_requires_comment_and_validate_actor(svc):
    detail = make_project(svc)
    pid = detail["project"]["id"]
    with pytest.raises(ServiceError) as exc:
        svc.start_project(pid, "")
    assert exc.value.code == "actor_required"
    with pytest.raises(ServiceError) as exc:
        svc.start_project(pid, "u_qty")
    assert exc.value.code == "forbidden"
    detail = svc.start_project(pid, "u_owner")
    gate = entry(detail, "S1_DWG")["pending_gate"]
    with pytest.raises(ServiceError) as exc:
        svc.decide_gate(pid, gate["id"], "u_owner", "changes_requested", "   ")
    assert exc.value.code == "comment_required"
    with pytest.raises(ServiceError) as exc:
        svc.decide_gate(pid, gate["id"], "u_owner", "reject", "x")
    assert exc.value.code == "bad_decision"


def test_final_change_request_requires_valid_target(svc):
    detail = make_project(svc, effect_mode="disabled")
    pid = detail["project"]["id"]
    svc.start_project(pid, "u_owner")
    for key in ("S1_DWG", "S2_QTO", "S3_COST", "S4_TEXT"):
        detail = svc.get_project(pid)
        gate = entry(detail, key)["pending_gate"]
        svc.decide_gate(pid, gate["id"], "u_owner", "approve", "ok")
    detail = svc.get_project(pid)
    gate = entry(detail, "S5_PACKAGE")["pending_gate"]
    with pytest.raises(ServiceError) as exc:
        svc.decide_gate(pid, gate["id"], "u_owner", "changes_requested", "需修改")
    assert exc.value.code == "target_required"
    with pytest.raises(ServiceError) as exc:
        svc.decide_gate(pid, gate["id"], "u_owner", "changes_requested", "需修改", "ER_RENDER")
    assert exc.value.code == "target_required"
    # Gate stays pending and usable after failed validation.
    detail = svc.decide_gate(pid, gate["id"], "u_owner", "changes_requested", "需修改", "S4_TEXT")
    assert entry(detail, "S4_TEXT")["status"] == "changes_requested"
    assert entry(detail, "S5_PACKAGE")["status"] == "invalidated"


def test_standard_center_draft_publish_and_versioning(svc):
    standards = svc.list_standards()
    assert len(standards) >= 5
    assert any(s["code"] == "STD-IMPL-TEMPLATE" and s["status"] == "draft" for s in standards)

    draft = svc.create_standard(
        "u_owner",
        {
            "code": "STD-TEST-LEDGER",
            "title": "测试用企业标准",
            "category": "审查要点",
            "version": "v0.1-draft",
            "content_md": "第一条：测试。",
        },
    )
    assert draft["status"] == "draft"
    with pytest.raises(ServiceError) as exc:
        svc.publish_standard(draft["id"], "u_owner")
    assert exc.value.code == "forbidden"
    published = svc.publish_standard(draft["id"], "u_standards")
    assert published["status"] == "published"
    assert published["published_by_name"] == "陈工"
    assert published["effective_date"]
    with pytest.raises(ServiceError) as exc:
        svc.publish_standard(draft["id"], "u_standards")
    assert exc.value.code == "already_published"
    draft2 = svc.create_standard(
        "u_owner",
        {"code": "STD-TEST-LEDGER", "title": "测试用企业标准", "category": "审查要点", "version": "v0.2", "content_md": "第二条：更新。"},
    )
    svc.publish_standard(draft2["id"], "u_standards")
    versions = [s for s in svc.list_standards() if s["code"] == "STD-TEST-LEDGER"]
    assert {v["version"]: v["status"] for v in versions} == {"v0.1-draft": "superseded", "v0.2": "published"}
    with pytest.raises(ServiceError) as exc:
        svc.create_standard(
            "u_owner",
            {"code": "STD-TEST-LEDGER", "title": "重复版本", "version": "v0.2", "content_md": "x"},
        )
    assert exc.value.code == "duplicate"


def test_project_payload_validation(svc):
    with pytest.raises(ServiceError):
        svc.create_project("u_owner", create_payload(name=""))
    with pytest.raises(ServiceError):
        svc.create_project("u_owner", create_payload(template_ref=""))
    with pytest.raises(ServiceError):
        svc.create_project("u_owner", create_payload(effect_mode="nonsense"))
    with pytest.raises(ServiceError):
        svc.create_project("u_owner", create_payload(scheme={"gfa": 100, "footprint_area": 200}))
    with pytest.raises(ServiceError):
        svc.create_project("u_owner", create_payload(scheme={"floors": 0}))


def test_artifact_download_metadata_and_frozen_kickoff_hash(svc):
    detail = make_project(svc, effect_mode="disabled")
    pid = detail["project"]["id"]
    detail = svc.start_project(pid, "u_owner")
    art = entry(detail, "S1_DWG")["artifact"]
    meta = svc.artifact_download(art["id"])
    assert meta["sha256"] == art["sha256"]
    assert meta["size"] > 0
    assert meta["file_name"].endswith(".zip")
    # kickoff is confirmed and carries a content hash; starting twice is rejected.
    assert detail["kickoff"]["content_hash"]
    with pytest.raises(ServiceError) as exc:
        svc.start_project(pid, "u_owner")
    assert exc.value.code == "already_started"

