from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request

import pytest

from platform_app.server import create_server
from .conftest import create_payload, entry


@pytest.fixture
def live_server(svc):
    server = create_server(svc, "127.0.0.1", 0)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    try:
        yield base, svc
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def _request(base, path, method="GET", body=None, actor=None):
    data = None if body is None else json.dumps(body).encode("utf-8")
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    if actor:
        headers["X-Actor-Id"] = actor
    request = urllib.request.Request(base + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            raw = response.read()
            content_type = response.headers.get("Content-Type", "")
            payload = json.loads(raw.decode("utf-8")) if "application/json" in content_type else raw
            return response.status, payload, dict(response.headers)
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        content_type = exc.headers.get("Content-Type", "")
        payload = json.loads(raw.decode("utf-8")) if "application/json" in content_type else raw
        return exc.code, payload, dict(exc.headers)


def test_static_workbench_and_health(live_server):
    base, _ = live_server
    status, payload, _headers = _request(base, "/api/health")
    assert status == 200
    assert payload["ok"] is True
    assert payload["version"] == "0.3.0"
    status, raw, headers = _request(base, "/")
    assert status == 200
    assert "text/html" in headers["Content-Type"]
    assert "设计生产智能体平台" in raw.decode("utf-8")
    assert "app.js" in raw.decode("utf-8")
    status, app_js, headers = _request(base, "/static/app.js")
    assert status == 200
    assert "javascript" in headers["Content-Type"]
    assert "design-platform.actor" in app_js.decode("utf-8")
    status, css, headers = _request(base, "/static/styles.css")
    assert status == 200
    assert "css" in headers["Content-Type"]
    assert ".pipeline-panel" in css.decode("utf-8")
    status, payload, _headers = _request(base, "/static/../../etc/passwd")
    assert status in (403, 404)


def test_api_create_start_and_approve(live_server):
    base, _ = live_server
    status, payload, _headers = _request(base, "/api/projects", "POST", create_payload())
    assert status == 401
    assert payload["code"] == "actor_required"
    status, payload, _headers = _request(base, "/api/projects", "POST", create_payload(), actor="u_owner")
    assert status == 201
    pid = payload["project"]["id"]
    assert payload["action"]["kind"] == "confirm_kickoff"
    status, payload, _headers = _request(base, f"/api/projects/{pid}/start", "POST", {}, actor="u_owner")
    assert status == 200
    s1 = entry(payload, "S1_DWG")
    assert s1["status"] == "waiting_gate"
    gate_id = s1["pending_gate"]["id"]
    status, payload, _headers = _request(
        base, f"/api/projects/{pid}/gates/{gate_id}/decision", "POST",
        {"decision": "approve", "comment": "通过（API 测试）"}, actor="u_reviewer",
    )
    assert status == 200
    assert entry(payload, "S1_DWG")["status"] == "approved"
    assert entry(payload, "S2_QTO")["status"] == "waiting_gate"
    status, payload, _headers = _request(base, f"/api/projects/{pid}/gates/{gate_id}/decision", "POST", {"decision": "approve"}, actor="u_owner")
    assert status == 409
    assert payload["code"] == "gate_closed"
    status, payload, _headers = _request(base, "/api/does-not-exist")
    assert status == 404
    assert payload["code"] == "not_found"


def test_api_artifact_download_and_standards(live_server):
    base, _ = live_server
    status, payload, _headers = _request(base, "/api/projects", "POST", create_payload(effect_mode="disabled"), actor="u_owner")
    assert status == 201
    pid = payload["project"]["id"]
    status, payload, _headers = _request(base, f"/api/projects/{pid}/start", "POST", {}, actor="u_owner")
    assert status == 200
    art = entry(payload, "S1_DWG")["artifact"]
    request = urllib.request.Request(base + art["download_url"])
    with urllib.request.urlopen(request, timeout=10) as response:
        data = response.read()
        headers = {k.lower(): v for k, v in response.headers.items()}
    assert response.status == 200
    assert headers["content-type"].startswith("application/zip")
    assert "filename*=utf-8''" in headers["content-disposition"].lower()
    assert data.startswith(b"PK")
    assert len(data) > 100
    status, standards, _headers = _request(base, "/api/standards")
    assert status == 200
    assert any(s["code"] == "STD-IMPL-TEMPLATE" and s["status"] == "draft" for s in standards["standards"])
    draft_payload = {
        "code": "STD-API-TEST",
        "title": "API 测试标准",
        "category": "审查要点",
        "version": "v0.1",
        "content_md": "用于 API 测试。",
    }
    status, draft, _headers = _request(base, "/api/standards", "POST", draft_payload, actor="u_owner")
    assert status == 201
    sid = draft["id"]
    status, payload, _headers = _request(base, f"/api/standards/{sid}/publish", "POST", {}, actor="u_owner")
    assert status == 403
    status, published, _headers = _request(base, f"/api/standards/{sid}/publish", "POST", {}, actor="u_standards")
    assert status == 200
    assert published["status"] == "published"
