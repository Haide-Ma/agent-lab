"""Business rules and state machine for the V0.3.0 mainline MVP."""

from __future__ import annotations

import json
import hashlib
import os
import re
import threading
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from . import generator
from .db import (
    DEFAULT_PROTECTED,
    DEFAULT_SCHEME,
    EFFECT_MODES,
    GAP_OPTIONS,
    connect,
    init_db,
    json_dumps,
    new_id,
    sha256_text,
    utcnow,
)


MAINLINE = [
    ("S1_DWG", "S1 施工图设计", "G-DWG", 1),
    ("S2_QTO", "S2 工程算量", "G-QTO", 2),
    ("S3_COST", "S3 造价", "G-COST", 3),
    ("S4_TEXT", "S4 实施方案文本", "G-TEXT", 4),
    ("S5_PACKAGE", "S5 成果打包", "G-FINAL", 5),
]
MAINLINE_BY_KEY = {key: (key, title, gate, order) for key, title, gate, order in MAINLINE}
EFFECT_STEP = ("ER_RENDER", "效果图分支", "G-RENDER", 1)
EFFECT_BY_KEY = {EFFECT_STEP[0]: EFFECT_STEP}
ARTIFACT_LABEL = {
    "S1_DWG": "施工图成果包",
    "S2_QTO": "工程量成果",
    "S3_COST": "造价成果",
    "S4_TEXT": "实施方案文本",
    "S5_PACKAGE": "完整实施方案包",
    "ER_RENDER": "效果图",
}
PRODUCER = {
    "S1_DWG": "A-PR-DWG · 演示图纸适配器",
    "S2_QTO": "A-PR-QTO · 演示算量适配器",
    "S3_COST": "A-PR-COST · 演示造价适配器",
    "S4_TEXT": "A-PR-TEXT · 演示文本适配器",
    "S5_PACKAGE": "工作台 · 演示打包服务",
    "ER_RENDER": "A-PR-RENDER · 演示效果图适配器",
}
GATE_ROLES = {
    "G-DWG": ("project_owner", "discipline_reviewer"),
    "G-QTO": ("qty_lead", "project_owner"),
    "G-COST": ("cost_lead", "project_owner"),
    "G-TEXT": ("project_owner", "discipline_reviewer"),
    "G-FINAL": ("project_owner",),
    "G-RENDER": ("project_owner", "discipline_reviewer"),
}
ROLE_LABEL = {
    "project_owner": "项目负责人",
    "discipline_reviewer": "专业校审",
    "qty_lead": "算量负责人",
    "cost_lead": "造价负责人",
    "standards_admin": "标准管理员",
    "admin": "平台管理员",
}


class ServiceError(Exception):
    def __init__(self, message: str, code: str = "bad_request", http_status: int = 400):
        super().__init__(message)
        self.message = message
        self.code = code
        self.http_status = http_status


def _row(row: Any) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


def _loads(value: str | None) -> Any:
    if not value:
        return None
    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return None


def _today() -> str:
    return date.today().isoformat()


class PlatformService:
    def __init__(self, data_dir: str | Path | None = None) -> None:
        if data_dir is None:
            data_dir = os.environ.get("PLATFORM_DATA_DIR") or Path(__file__).resolve().parent.parent / "data"
        self.data_dir = Path(data_dir).resolve()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.data_dir / "platform.db"
        self._lock = threading.RLock()
        init_db(self.db_path)

    # ------------------------------------------------------------------
    # low level helpers
    # ------------------------------------------------------------------
    def _connect(self):
        return connect(self.db_path)

    def _actor(self, conn, actor_id: str | None) -> dict[str, Any]:
        if not actor_id:
            raise ServiceError("缺少当前操作人。请在页头选择操作人。", "actor_required", 401)
        user = conn.execute("SELECT * FROM users WHERE id=? AND active=1", (actor_id,)).fetchone()
        if not user:
            raise ServiceError("当前操作人无效或已停用。", "actor_invalid", 401)
        return dict(user)

    @staticmethod
    def _require_role(actor: dict[str, Any], roles: tuple[str, ...], action: str) -> None:
        if actor["role"] not in roles:
            allowed = "、".join(ROLE_LABEL.get(r, r) for r in roles)
            raise ServiceError(
                f"{actor['name']}（{ROLE_LABEL.get(actor['role'], actor['role'])}）不能执行“{action}”；"
                f"需要角色：{allowed}。请切换页头的当前操作人。",
                "forbidden",
                403,
            )

    def _event(
        self,
        conn,
        project_id: str | None,
        run_id: str | None,
        actor: dict[str, Any] | None,
        event_type: str,
        message: str,
        payload: dict[str, Any] | None = None,
    ) -> None:
        conn.execute(
            """INSERT INTO events(project_id, run_id, actor_id, actor_name, event_type, message, payload_json, created_at)
               VALUES(?,?,?,?,?,?,?,?)""",
            (
                project_id,
                run_id,
                actor["id"] if actor else None,
                actor["name"] if actor else "系统",
                event_type,
                message,
                json_dumps(payload or {}),
                utcnow(),
            ),
        )

    def _get_project(self, conn, project_id: str) -> dict[str, Any]:
        row = conn.execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone()
        if not row:
            raise ServiceError("项目不存在。", "not_found", 404)
        return dict(row)

    def _get_kickoff(self, conn, project_id: str) -> dict[str, Any]:
        row = conn.execute(
            "SELECT * FROM kickoff_cards WHERE project_id=? ORDER BY version_no DESC LIMIT 1",
            (project_id,),
        ).fetchone()
        if not row:
            raise ServiceError("项目缺少启动卡。", "kickoff_missing", 409)
        return dict(row)

    def _get_run(self, conn, project_id: str) -> dict[str, Any] | None:
        return _row(conn.execute("SELECT * FROM runs WHERE project_id=?", (project_id,)).fetchone())

    def _standard_map(self, conn) -> dict[str, dict[str, Any]]:
        rows = conn.execute("SELECT * FROM standards WHERE status='published'").fetchall()
        return {row["code"]: dict(row) for row in rows}

    def _safe_name(self, name: str) -> str:
        cleaned = re.sub(r'[\\/:*?"<>|]+', "_", name).strip() or "artifact"
        return cleaned[:180]

    def _write_file(self, project_id: str, step_key: str, version: int, file_obj: dict[str, Any]) -> tuple[str, str, str]:
        name = self._safe_name(str(file_obj["name"]))
        folder = self.data_dir / "projects" / project_id / "artifacts" / step_key / f"v{version}"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / name
        content = file_obj["content"]
        if isinstance(content, str):
            content = content.encode("utf-8")
        path.write_bytes(content)
        return name, path.relative_to(self.data_dir).as_posix(), str(file_obj["media_type"])

    def _read_artifact_content(self, artifact: dict[str, Any]) -> bytes:
        path = (self.data_dir / artifact["file_path"]).resolve()
        try:
            path.relative_to(self.data_dir)
        except ValueError as exc:
            raise ServiceError("工件路径越界。", "forbidden", 403) from exc
        if not path.exists():
            raise ServiceError("工件文件不存在。", "artifact_file_missing", 409)
        return path.read_bytes()

    # ------------------------------------------------------------------
    # meta / users / standards
    # ------------------------------------------------------------------
    def get_meta(self) -> dict[str, Any]:
        from . import version

        conn = self._connect()
        try:
            users = [dict(r) for r in conn.execute("SELECT id, name, role, title FROM users WHERE active=1 ORDER BY id").fetchall()]
        finally:
            conn.close()
        return {
            "version": version(),
            "users": users,
            "gap_options": GAP_OPTIONS,
            "protected_elements": DEFAULT_PROTECTED,
            "default_scheme": DEFAULT_SCHEME,
            "effect_modes": [{"value": k, "label": v} for k, v in EFFECT_MODES.items()],
            "mainline": [
                {"step_key": k, "title": t, "gate_code": g, "order": o} for k, t, g, o in MAINLINE
            ],
            "effect_step": {"step_key": EFFECT_STEP[0], "title": EFFECT_STEP[1], "gate_code": EFFECT_STEP[2]},
            "gate_roles": {k: list(v) for k, v in GATE_ROLES.items()},
            "entity_limits": {
                "demo_adapters": True,
                "local_identity_switch": True,
                "effect_branch": True,
                "approved_version_handoff": True,
            },
        }

    def list_standards(self) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute(
                """SELECT s.*, cu.name AS created_by_name, pu.name AS published_by_name
                   FROM standards s
                   LEFT JOIN users cu ON cu.id=s.created_by
                   LEFT JOIN users pu ON pu.id=s.published_by
                   ORDER BY CASE s.status WHEN 'published' THEN 0 WHEN 'draft' THEN 1 ELSE 2 END,
                            s.code, s.created_at DESC"""
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def create_standard(self, actor_id: str | None, payload: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            conn = self._connect()
            try:
                actor = self._actor(conn, actor_id)
                code = str(payload.get("code") or "").strip().upper()
                title = str(payload.get("title") or "").strip()
                category = str(payload.get("category") or "通用").strip()
                version_label = str(payload.get("version") or "v0.1-draft").strip()
                content = str(payload.get("content_md") or payload.get("summary") or "").strip()
                if not code or not title or not content:
                    raise ServiceError("标准/模板需要填写编号、标题和内容摘要。")
                exists = conn.execute(
                    "SELECT 1 FROM standards WHERE code=? AND version=?", (code, version_label)
                ).fetchone()
                if exists:
                    raise ServiceError("同一编号和版本已经存在，请换一个版本号。", "duplicate", 409)
                sid = new_id("std")
                now = utcnow()
                with conn:
                    conn.execute(
                        """INSERT INTO standards(id, code, title, category, version, status, content_md, created_by, created_at)
                           VALUES(?,?,?,?,?,?,?,?,?)""",
                        (sid, code, title, category, version_label, "draft", content, actor["id"], now),
                    )
                    self._event(conn, None, None, actor, "standard_proposed", f"提交标准/模板草案：{title}（{code} {version_label}）")
                return self._standard(conn, sid)
            finally:
                conn.close()

    def _standard(self, conn, sid: str) -> dict[str, Any]:
        row = conn.execute(
            """SELECT s.*, cu.name AS created_by_name, pu.name AS published_by_name
               FROM standards s LEFT JOIN users cu ON cu.id=s.created_by
               LEFT JOIN users pu ON pu.id=s.published_by WHERE s.id=?""",
            (sid,),
        ).fetchone()
        if not row:
            raise ServiceError("标准不存在。", "not_found", 404)
        return dict(row)

    def publish_standard(self, sid: str, actor_id: str | None) -> dict[str, Any]:
        with self._lock:
            conn = self._connect()
            try:
                actor = self._actor(conn, actor_id)
                self._require_role(actor, ("standards_admin",), "发布标准/模板")
                item = self._standard(conn, sid)
                if item["status"] == "published":
                    raise ServiceError("该标准/模板已经发布，无需重复发布。", "already_published", 409)
                now = utcnow()
                with conn:
                    conn.execute(
                        "UPDATE standards SET status='superseded' WHERE code=? AND status='published' AND id<>?",
                        (item["code"], sid),
                    )
                    conn.execute(
                        "UPDATE standards SET status='published', published_by=?, published_at=?, effective_date=COALESCE(effective_date, ?) WHERE id=?",
                        (actor["id"], now, _today(), sid),
                    )
                    self._event(
                        conn,
                        None,
                        None,
                        actor,
                        "standard_published",
                        f"发布标准/模板：{item['title']}（{item['code']} {item['version']}）",
                    )
                return self._standard(conn, sid)
            finally:
                conn.close()

    # ------------------------------------------------------------------
    # projects
    # ------------------------------------------------------------------
    def create_project(self, actor_id: str | None, payload: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            conn = self._connect()
            try:
                actor = self._actor(conn, actor_id)
                name = str(payload.get("name") or "").strip()
                if not name:
                    raise ServiceError("项目名称不能为空。")
                template_ref = str(payload.get("template_ref") or "").strip()
                if not template_ref:
                    raise ServiceError("模板引用不能为空。真实模板可以后续提供，但必须先写明模板引用/占位版本。")
                effect_mode = str(payload.get("effect_mode") or "parallel_in_package")
                if effect_mode not in EFFECT_MODES:
                    raise ServiceError("效果图模式无效。")
                incoming = payload.get("scheme") if isinstance(payload.get("scheme"), dict) else {}
                scheme = {**DEFAULT_SCHEME, **incoming}
                scheme["gaps"] = [str(g) for g in (scheme.get("gaps") or []) if str(g).strip()]
                if not str(scheme.get("scheme_name") or "").strip():
                    raise ServiceError("设计方案名称不能为空。")
                try:
                    floors = int(scheme.get("floors"))
                    footprint = float(scheme.get("footprint_area"))
                    gfa = float(scheme.get("gfa"))
                except (TypeError, ValueError) as exc:
                    raise ServiceError("层数、基底面积、总建筑面积必须为数字。") from exc
                if floors <= 0 or footprint <= 0 or gfa <= 0:
                    raise ServiceError("层数、基底面积、总建筑面积必须大于 0。")
                if gfa + 0.001 < footprint:
                    raise ServiceError("总建筑面积不应小于基底面积。")
                scheme.update({"floors": floors, "footprint_area": footprint, "gfa": gfa})
                now = datetime.now(timezone.utc)
                code = f"P-{now.strftime('%Y%m%d')}-{new_id('x').split('_')[-1][:4].upper()}"
                pid = new_id("prj")
                kid = new_id("kick")
                owner_id = actor["id"] if actor["role"] == "project_owner" else "u_owner"
                description = str(payload.get("description") or "").strip()
                scope = str(payload.get("scope") or "").strip() or str(scheme.get("scheme_summary") or "").strip()
                if not scope:
                    scope = "按启动卡和冻结设计方案完成施工图、算量、造价、文本与成果打包。"
                with conn:
                    conn.execute(
                        """INSERT INTO projects(id, code, name, description, status, owner_id, created_by, created_at, updated_at)
                           VALUES(?,?,?,?,?,?,?,?,?)""",
                        (pid, code, name, description, "kickoff_draft", owner_id, actor["id"], utcnow(), utcnow()),
                    )
                    conn.execute(
                        """INSERT INTO kickoff_cards
                           (id, project_id, version_no, status, scope, template_ref, effect_mode, scheme_json, protected_json, created_at)
                           VALUES(?,?,?,?,?,?,?,?,?,?)""",
                        (
                            kid,
                            pid,
                            1,
                            "draft",
                            scope,
                            template_ref,
                            effect_mode,
                            json.dumps(scheme, ensure_ascii=False),
                            json.dumps(DEFAULT_PROTECTED, ensure_ascii=False),
                            utcnow(),
                        ),
                    )
                    self._event(
                        conn,
                        pid,
                        None,
                        actor,
                        "project_created",
                        f"创建项目 {name}，生成启动卡草稿（{EFFECT_MODES[effect_mode]}）",
                        {"code": code, "template_ref": template_ref},
                    )
                return self.get_project(pid)
            finally:
                conn.close()

    def list_projects(self) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            projects = [dict(r) for r in conn.execute("SELECT * FROM projects ORDER BY updated_at DESC, created_at DESC").fetchall()]
            for project in projects:
                kickoff = conn.execute(
                    "SELECT * FROM kickoff_cards WHERE project_id=? ORDER BY version_no DESC LIMIT 1",
                    (project["id"],),
                ).fetchone()
                run = conn.execute("SELECT * FROM runs WHERE project_id=?", (project["id"],)).fetchone()
                owner = conn.execute("SELECT name FROM users WHERE id=?", (project["owner_id"],)).fetchone()
                project["owner_name"] = owner["name"] if owner else project["owner_id"]
                project["effect_mode"] = kickoff["effect_mode"] if kickoff else None
                project["template_ref"] = kickoff["template_ref"] if kickoff else None
                project["run_status"] = run["status"] if run else None
                project["run_id"] = run["id"] if run else None
                project["current_step"] = run["current_step"] if run else None
                project["delivered_at"] = run["delivered_at"] if run else None
                project["kickoff_status"] = kickoff["status"] if kickoff else None
                project["pending_gates"] = 0
                if run:
                    project["pending_gates"] = conn.execute(
                        "SELECT COUNT(*) AS n FROM gates WHERE run_id=? AND status='pending'", (run["id"],)
                    ).fetchone()["n"]
            return projects
        finally:
            conn.close()

    def get_project(self, project_id: str) -> dict[str, Any]:
        conn = self._connect()
        try:
            project = self._get_project(conn, project_id)
            kickoff = self._get_kickoff(conn, project_id)
            run = self._get_run(conn, project_id)
            owner = conn.execute("SELECT name FROM users WHERE id=?", (project["owner_id"],)).fetchone()
            result: dict[str, Any] = {
                "project": project,
                "owner_name": owner["name"] if owner else project["owner_id"],
                "kickoff": {
                    **kickoff,
                    "scheme": _loads(kickoff["scheme_json"]) or {},
                    "protected_elements": _loads(kickoff["protected_json"]) or [],
                    "effect_mode_label": EFFECT_MODES.get(kickoff["effect_mode"], kickoff["effect_mode"]),
                },
                "run": run,
                "steps": [],
                "artifacts": [],
                "events": [],
                "generated_at": utcnow(),
                "demo_notice": generator.DEMO_WARNING,
            }
            result["events"] = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM events WHERE project_id=? ORDER BY id", (project["id"],)
                ).fetchall()
            ]
            if run:
                steps = [dict(r) for r in conn.execute(
                    """SELECT * FROM steps WHERE run_id=?
                       ORDER BY CASE branch WHEN 'main' THEN 0 ELSE 1 END, order_index, step_key""",
                    (run["id"],),
                ).fetchall()]
                artifacts = [dict(r) for r in conn.execute(
                    "SELECT * FROM artifacts WHERE run_id=? ORDER BY created_at, version", (run["id"],)
                ).fetchall()]
                gates = [dict(r) for r in conn.execute(
                    "SELECT * FROM gates WHERE run_id=? ORDER BY created_at, rowid", (run["id"],)
                ).fetchall()]
                reviews = [dict(r) for r in conn.execute(
                    "SELECT * FROM expert_reviews WHERE run_id=? ORDER BY created_at, rowid", (run["id"],)
                ).fetchall()]
                art_by_id = {a["id"]: a for a in artifacts}
                gate_by_step: dict[str, list[dict[str, Any]]] = {}
                for g in gates:
                    gate_by_step.setdefault(g["step_id"], []).append(g)
                review_by_artifact: dict[str, list[dict[str, Any]]] = {}
                for rv in reviews:
                    rv["findings"] = _loads(rv["findings_json"]) or []
                    review_by_artifact.setdefault(rv["artifact_id"], []).append(rv)
                for art in artifacts:
                    art["data"] = _loads(art["data_json"]) or {}
                    art["download_url"] = f"/api/artifacts/{art['id']}/download"
                for step in steps:
                    step_gates = gate_by_step.get(step["id"], [])
                    pending = next((g for g in step_gates if g["status"] == "pending"), None)
                    closed = [g for g in step_gates if g["status"] != "pending"]
                    last_gate = closed[-1] if closed else None
                    current_art = art_by_id.get(step.get("artifact_id") or "")
                    step["artifact"] = current_art
                    step["pending_gate"] = pending
                    step["last_gate"] = last_gate
                    step["reviews"] = review_by_artifact.get(step.get("artifact_id") or "", [])
                    step["gate_code"] = step.get("gate_code")
                    step["effect_mode"] = kickoff["effect_mode"]
                result["steps"] = steps
                result["artifacts"] = artifacts
                result["gates"] = gates
                # action hint for the UI: gates/changes can be worked independently
                changes = [s for s in steps if s["status"] == "changes_requested"]
                blocked = [s for s in steps if s["status"] == "blocked"]
                pending_steps = [s for s in steps if s["status"] == "waiting_gate" and s.get("pending_gate")]
                if run["status"] == "delivered":
                    result["action"] = {"kind": "delivered"}
                elif blocked:
                    result["action"] = {"kind": "blocked", "step_id": blocked[0]["id"]}
                elif pending_steps:
                    result["action"] = {"kind": "gate", "step_id": pending_steps[0]["id"], "gate_id": pending_steps[0]["pending_gate"]["id"]}
                elif changes:
                    result["action"] = {"kind": "regenerate", "step_id": changes[0]["id"]}
                elif run["status"] == "waiting_dependency":
                    result["action"] = {"kind": "wait_effect"}
                else:
                    result["action"] = {"kind": "idle"}
            else:
                result["action"] = {"kind": "confirm_kickoff"}
            return result
        finally:
            conn.close()

    # ------------------------------------------------------------------
    # kickoff + workflow
    # ------------------------------------------------------------------
    def start_project(self, project_id: str, actor_id: str | None) -> dict[str, Any]:
        with self._lock:
            conn = self._connect()
            try:
                actor = self._actor(conn, actor_id)
                self._require_role(actor, ("project_owner",), "确认启动卡并启动主线")
                project = self._get_project(conn, project_id)
                kickoff = self._get_kickoff(conn, project_id)
                if self._get_run(conn, project_id):
                    raise ServiceError("该项目主线已经启动。", "already_started", 409)
                if kickoff["status"] != "draft":
                    raise ServiceError("启动卡不是草稿状态。", "kickoff_not_draft", 409)
                scheme = _loads(kickoff["scheme_json"]) or {}
                protected = _loads(kickoff["protected_json"]) or []
                content_hash = sha256_text(
                    json_dumps(
                        {
                            "scope": kickoff["scope"],
                            "template_ref": kickoff["template_ref"],
                            "effect_mode": kickoff["effect_mode"],
                            "scheme": scheme,
                            "protected": protected,
                        }
                    )
                )
                now = utcnow()
                run_id = new_id("run")
                with conn:
                    conn.execute(
                        "UPDATE kickoff_cards SET status='confirmed', content_hash=?, confirmed_by=?, confirmed_at=? WHERE id=?",
                        (content_hash, actor["id"], now, kickoff["id"]),
                    )
                    conn.execute(
                        "UPDATE projects SET status='active', updated_at=? WHERE id=?", (now, project_id)
                    )
                    conn.execute(
                        "INSERT INTO runs(id, project_id, kickoff_id, status, current_step, started_at, updated_at) VALUES(?,?,?,?,?,?,?)",
                        (run_id, project_id, kickoff["id"], "active", "S1_DWG", now, now),
                    )
                    self._event(conn, project_id, run_id, actor, "kickoff_confirmed", "确认启动卡，冻结设计方案与受保护要素", {"content_hash": content_hash})
                    self._event(conn, project_id, run_id, actor, "run_started", "总调度启动主线：S1 施工图设计 → G-DWG")
                kickoff = self._get_kickoff(conn, project_id)
                run = self._get_run(conn, project_id)
                assert run
                self._ensure_step(conn, project, kickoff, run, "S1_DWG", actor)
                return self.get_project(project_id)
            finally:
                conn.close()

    def _new_step(self, conn, run_id: str, key: str, branch: str, title: str, gate_code: str, order_index: int) -> dict[str, Any]:
        now = utcnow()
        sid = new_id("step")
        with conn:
            conn.execute(
                """INSERT INTO steps(id, run_id, branch, step_key, title, order_index, attempt_no, status, gate_code, created_at, updated_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                (sid, run_id, branch, key, title, order_index, 1, "pending", gate_code, now, now),
            )
            self._event(conn, None, run_id, None, "step_created", f"创建步骤 {title}（{key}）")
        return dict(conn.execute("SELECT * FROM steps WHERE id=?", (sid,)).fetchone())

    def _ensure_step(self, conn, project: dict[str, Any], kickoff: dict[str, Any], run: dict[str, Any], key: str, actor: dict[str, Any], feedback: str = "") -> dict[str, Any]:
        step = _row(conn.execute("SELECT * FROM steps WHERE run_id=? AND step_key=?", (run["id"], key)).fetchone())
        if step is None:
            if key == "ER_RENDER":
                _, title, gate, order = EFFECT_STEP
                branch = "effect"
            else:
                _, title, gate, order = MAINLINE_BY_KEY[key]
                branch = "main"
            step = self._new_step(conn, run["id"], key, branch, title, gate, order)
        elif step["status"] == "approved":
            return step
        elif step["status"] in ("waiting_gate", "blocked"):
            return step
        elif step["status"] in ("invalidated", "pending", "changes_requested"):
            new_attempt = int(step["attempt_no"]) + 1
            with conn:
                conn.execute(
                    "UPDATE steps SET attempt_no=?, status='pending', artifact_id=NULL, blocked_reason=NULL, updated_at=? WHERE id=?",
                    (new_attempt, utcnow(), step["id"]),
                )
            step = dict(conn.execute("SELECT * FROM steps WHERE id=?", (step["id"],)).fetchone())
        else:
            return step
        return self._generate(conn, project, kickoff, run, step, actor, feedback)

    def _gate_open(self, conn, run_id: str, step: dict[str, Any], artifact: dict[str, Any], actor: dict[str, Any]) -> None:
        gate_id = new_id("gate")
        with conn:
            conn.execute(
                """INSERT INTO gates(id, run_id, step_id, gate_code, status, subject_artifact_id, subject_sha256, created_at)
                   VALUES(?,?,?,?,?,?,?,?)""",
                (gate_id, run_id, step["id"], step["gate_code"], "pending", artifact["id"], artifact["sha256"], utcnow()),
            )
            self._event(conn, artifact["project_id"], run_id, actor, "gate_opened", f"{step['gate_code']} 等待人工审核", {"step_key": step["step_key"], "gate_id": gate_id, "artifact_id": artifact["id"]})

    def _sync_run(self, conn, run_id: str, project_id: str, status: str, current_step: str | None) -> None:
        now = utcnow()
        with conn:
            conn.execute("UPDATE runs SET status=?, current_step=?, updated_at=? WHERE id=?", (status, current_step, now, run_id))
            project_status = "delivered" if status == "delivered" else ("waiting_dependency" if status == "waiting_dependency" else "active")
            conn.execute("UPDATE projects SET status=?, updated_at=? WHERE id=?", (project_status, now, project_id))

    def _generate(self, conn, project: dict[str, Any], kickoff: dict[str, Any], run: dict[str, Any], step: dict[str, Any], actor: dict[str, Any], feedback: str = "") -> dict[str, Any]:
        key = step["step_key"]
        scheme = _loads(kickoff["scheme_json"]) or {}
        standards = self._standard_map(conn)
        version = int(step["attempt_no"])
        approved = {
            a["step_key"]: a
            for a in [dict(r) for r in conn.execute("SELECT * FROM artifacts WHERE run_id=? AND status='approved'", (run["id"],)).fetchall()]
        }
        feedback = (feedback or "").strip()
        generated: dict[str, Any]
        if key == "S1_DWG":
            gaps = list(scheme.get("gaps") or []) if version == 1 else []
            if version > 1 and scheme.get("gaps"):
                feedback = (feedback + "；演示补图：按上轮缺口补齐施工图清单").strip("；")
            generated = generator.generate_drawings(project, scheme, kickoff["template_ref"], version, standards, gaps)
            reviews = generator.review_drawings(scheme, generated["data"], version)
        elif key == "ER_RENDER":
            src = approved.get("S1_DWG")
            if not src:
                raise ServiceError("效果图分支需要 G-DWG 批准的施工图。", "dependency_missing", 409)
            source = {"version": src["version"], "sha256": src["sha256"], "artifact_id": src["id"], "file_name": src["file_name"]}
            generated = generator.generate_effect(scheme, version, source, feedback)
            reviews = []
        elif key == "S2_QTO":
            src = approved.get("S1_DWG")
            if not src:
                raise ServiceError("工程算量需要 G-DWG 批准的施工图。", "dependency_missing", 409)
            source = {"version": src["version"], "sha256": src["sha256"], "artifact_id": src["id"], "file_name": src["file_name"]}
            generated = generator.generate_quantities(scheme, _loads(src["data_json"]) or {}, version, standards, source, feedback)
            reviews = []
        elif key == "S3_COST":
            src = approved.get("S2_QTO")
            if not src:
                raise ServiceError("造价需要 G-QTO 批准的工程量成果。", "dependency_missing", 409)
            source = {"version": src["version"], "sha256": src["sha256"], "artifact_id": src["id"], "file_name": src["file_name"]}
            generated = generator.generate_cost(_loads(src["data_json"]) or {}, version, standards, source, feedback)
            reviews = []
        elif key == "S4_TEXT":
            s1, s2, s3 = approved.get("S1_DWG"), approved.get("S2_QTO"), approved.get("S3_COST")
            if not (s1 and s2 and s3):
                raise ServiceError("文本需要已批准的施工图、工程量和造价。", "dependency_missing", 409)
            sources = {
                "S1_DWG": {"version": s1["version"], "sha256": s1["sha256"], "artifact_id": s1["id"], "file_name": s1["file_name"]},
                "S2_QTO": {"version": s2["version"], "sha256": s2["sha256"], "artifact_id": s2["id"], "file_name": s2["file_name"]},
                "S3_COST": {"version": s3["version"], "sha256": s3["sha256"], "artifact_id": s3["id"], "file_name": s3["file_name"]},
            }
            for skey in ("S1_DWG", "S2_QTO", "S3_COST"):
                gate = conn.execute(
                    "SELECT id FROM gates WHERE step_id IN (SELECT id FROM steps WHERE run_id=? AND step_key=?) "
                    "AND status='approved' ORDER BY decided_at DESC, rowid DESC LIMIT 1",
                    (run["id"], skey),
                ).fetchone()
                sources[skey]["approval_id"] = gate["id"] if gate else None
            generated = generator.generate_text(
                project, scheme, _loads(s1["data_json"]) or {}, _loads(s2["data_json"]) or {}, _loads(s3["data_json"]) or {},
                version, kickoff["template_ref"], sources, feedback,
            )
            reviews = []
        elif key == "S5_PACKAGE":
            generated = self._generate_package(conn, project, kickoff, run, version, approved)
            reviews = []
        else:
            raise ServiceError(f"未知步骤：{key}", "unknown_step", 500)

        file_name, rel_path, media_type = self._write_file(project["id"], key, version, generated["file"])
        content = generated["file"]["content"]
        if isinstance(content, str):
            content = content.encode("utf-8")
        sha = hashlib.sha256(content).hexdigest()
        art_id = new_id("art")
        now = utcnow()
        with conn:
            conn.execute(
                """INSERT INTO artifacts(id, project_id, run_id, step_key, branch, artifact_type, version, status,
                   file_name, file_path, media_type, sha256, summary, data_json, produced_by, created_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    art_id,
                    project["id"],
                    run["id"],
                    key,
                    step["branch"],
                    key,
                    version,
                    "candidate",
                    file_name,
                    rel_path,
                    media_type,
                    sha,
                    generated["summary"],
                    json_dumps(generated["data"]),
                    PRODUCER[key],
                    now,
                ),
            )
            status = "waiting_gate"
            blocked_reason = None
            if key == "S1_DWG" and not generated["data"].get("complete", True):
                status = "blocked"
                gaps = generated["data"].get("gaps", [])
                blocked_reason = "施工图未达完整施工图深度，G-DWG 不可提交：" + ("；".join(gaps) if gaps else f"{generated['data'].get('missing_count', 0)} 项清单缺项")
            conn.execute(
                "UPDATE steps SET artifact_id=?, status=?, blocked_reason=?, updated_at=? WHERE id=?",
                (art_id, status, blocked_reason, now, step["id"]),
            )
            self._event(
                conn, project["id"], run["id"], actor, "artifact_generated",
                f"{step['title']} 生成候选成果 v{version}（{PRODUCER[key]}）",
                {"step_key": key, "artifact_id": art_id, "version": version, "summary": generated["summary"]},
            )
            if key == "S1_DWG":
                for rv in reviews:
                    conn.execute(
                        """INSERT INTO expert_reviews(id, run_id, step_id, artifact_id, expert_code, expert_name, discipline, verdict, summary, findings_json, created_at)
                           VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                        (
                            new_id("rv"), run["id"], step["id"], art_id, rv["expert_code"], rv["expert_name"],
                            rv["discipline"], rv["verdict"], rv["summary"], json_dumps(rv["findings"]), utcnow(),
                        ),
                    )
            if status == "blocked":
                self._event(conn, project["id"], run["id"], actor, "drawing_depth_blocked", blocked_reason or "施工图深度未达要求")
        step = dict(conn.execute("SELECT * FROM steps WHERE id=?", (step["id"],)).fetchone())
        if status == "blocked":
            self._sync_run(conn, run["id"], project["id"], "blocked", key)
        else:
            artifact = dict(conn.execute("SELECT * FROM artifacts WHERE id=?", (art_id,)).fetchone())
            self._gate_open(conn, run["id"], step, artifact, actor)
            self._sync_run(conn, run["id"], project["id"], "waiting_human", key)
        return step

    def _approved_with_gate(self, conn, run_id: str, step_key: str) -> dict[str, Any]:
        step = conn.execute("SELECT * FROM steps WHERE run_id=? AND step_key=?", (run_id, step_key)).fetchone()
        if not step or step["status"] != "approved" or not step["artifact_id"]:
            raise ServiceError(f"{step_key} 尚未批准，不能打包。", "dependency_missing", 409)
        art = dict(conn.execute("SELECT * FROM artifacts WHERE id=? AND status='approved'", (step["artifact_id"],)).fetchone() or {})
        gate = conn.execute(
            "SELECT * FROM gates WHERE step_id=? AND status='approved' ORDER BY decided_at DESC, rowid DESC LIMIT 1",
            (step["id"],),
        ).fetchone()
        if not art or not gate:
            raise ServiceError(f"{step_key} 缺少批准工件或审批记录。", "dependency_missing", 409)
        gate = dict(gate)
        art["gate_code"] = gate["gate_code"]
        art["signer_name"] = gate["signer_name"]
        art["decided_at"] = gate["decided_at"]
        art["comment"] = gate["comment"]
        art["approval_id"] = gate["id"]
        art["title"] = step["title"]
        art["content"] = self._read_artifact_content(art)
        return art

    def _generate_package(self, conn, project: dict[str, Any], kickoff: dict[str, Any], run: dict[str, Any], version: int, approved: dict[str, Any]) -> dict[str, Any]:
        included = [self._approved_with_gate(conn, run["id"], k) for k in ("S1_DWG", "S2_QTO", "S3_COST", "S4_TEXT")]
        effect_step = conn.execute("SELECT * FROM steps WHERE run_id=? AND step_key='ER_RENDER'", (run["id"],)).fetchone()
        effect_mode = kickoff["effect_mode"]
        included_effect = None
        separate_effect = None
        if effect_mode == "parallel_in_package":
            included_effect = self._approved_with_gate(conn, run["id"], "ER_RENDER")
        elif effect_mode == "separate_deliverable":
            if effect_step and effect_step["artifact_id"]:
                e = dict(conn.execute("SELECT * FROM artifacts WHERE id=?", (effect_step["artifact_id"],)).fetchone())
                separate_effect = e
        return generator.generate_package(project, kickoff, version, effect_mode, included, separate_effect, included_effect)

    def _maybe_assemble_package(self, conn, project: dict[str, Any], kickoff: dict[str, Any], run: dict[str, Any], actor: dict[str, Any]) -> dict[str, Any] | None:
        steps = {r["step_key"]: dict(r) for r in conn.execute("SELECT * FROM steps WHERE run_id=?", (run["id"],)).fetchall()}
        if any(steps.get(k, {}).get("status") != "approved" for k in ("S1_DWG", "S2_QTO", "S3_COST", "S4_TEXT")):
            return None
        if kickoff["effect_mode"] == "parallel_in_package" and steps.get("ER_RENDER", {}).get("status") != "approved":
            current = run["status"]
            if current != "waiting_dependency":
                self._sync_run(conn, run["id"], project["id"], "waiting_dependency", "S5_PACKAGE")
                self._event(conn, project["id"], run["id"], actor, "package_waiting_effect", "主线 S1–S4 已批准；按启动卡效果图为并行入包，等待 G-RENDER 通过后再打包（主线算量、造价、文本未被阻塞）")
            return None
        existing = steps.get("S5_PACKAGE")
        if existing and existing["status"] in ("waiting_gate", "approved"):
            return existing
        run = self._get_run(conn, project["id"]) or run
        return self._ensure_step(conn, project, kickoff, run, "S5_PACKAGE", actor)

    def _advance_after_approval(self, conn, project: dict[str, Any], kickoff: dict[str, Any], run: dict[str, Any], step: dict[str, Any], actor: dict[str, Any]) -> None:
        key = step["step_key"]
        if key == "S1_DWG":
            if kickoff["effect_mode"] in ("parallel_in_package", "separate_deliverable"):
                self._ensure_step(conn, project, kickoff, run, "ER_RENDER", actor)
            next_key = "S2_QTO"
        elif key == "S2_QTO":
            next_key = "S3_COST"
        elif key == "S3_COST":
            next_key = "S4_TEXT"
        elif key == "S4_TEXT":
            self._maybe_assemble_package(conn, project, kickoff, run, actor)
            return
        elif key == "ER_RENDER":
            self._maybe_assemble_package(conn, project, kickoff, run, actor)
            return
        elif key == "S5_PACKAGE":
            return
        else:
            return
        self._ensure_step(conn, project, kickoff, run, next_key, actor)

    def decide_gate(self, project_id: str, gate_id: str, actor_id: str | None, decision: str, comment: str = "", target_step: str | None = None) -> dict[str, Any]:
        with self._lock:
            conn = self._connect()
            try:
                actor = self._actor(conn, actor_id)
                project = self._get_project(conn, project_id)
                kickoff = self._get_kickoff(conn, project_id)
                run = self._get_run(conn, project_id)
                if not run:
                    raise ServiceError("项目尚未启动。", "not_started", 409)
                gate = _row(conn.execute("SELECT * FROM gates WHERE id=? AND run_id=?", (gate_id, run["id"])).fetchone())
                if not gate:
                    raise ServiceError("审批单不存在。", "not_found", 404)
                if gate["status"] != "pending":
                    raise ServiceError("该审批已经处理过，不能再次决定。", "gate_closed", 409)
                step = _row(conn.execute("SELECT * FROM steps WHERE id=?", (gate["step_id"],)).fetchone())
                art = _row(conn.execute("SELECT * FROM artifacts WHERE id=?", (gate["subject_artifact_id"],)).fetchone())
                if not step or not art:
                    raise ServiceError("审批对象缺失。", "dependency_missing", 409)
                if step["artifact_id"] != art["id"] or art["sha256"] != gate["subject_sha256"] or step["status"] != "waiting_gate":
                    raise ServiceError("审批对象与当前候选版本不一致，请刷新页面。", "stale_gate", 409)
                if decision not in ("approve", "changes_requested"):
                    raise ServiceError("不支持的审批决定。", "bad_decision", 400)
                self._require_role(actor, GATE_ROLES[gate["gate_code"]], f"{gate['gate_code']} {('通过' if decision == 'approve' else '要求修改')}")
                comment = (comment or "").strip()
                if decision == "changes_requested" and not comment:
                    raise ServiceError("要求修改时必须填写审核意见。", "comment_required", 400)
                now = utcnow()
                if decision == "approve":
                    with conn:
                        conn.execute(
                            "UPDATE gates SET status='approved', signer_id=?, signer_name=?, comment=?, decided_at=? WHERE id=?",
                            (actor["id"], actor["name"], comment, now, gate["id"]),
                        )
                        conn.execute("UPDATE artifacts SET status='approved' WHERE id=?", (art["id"],))
                        conn.execute("UPDATE steps SET status='approved', blocked_reason=NULL, updated_at=? WHERE id=?", (now, step["id"]))
                        self._event(conn, project_id, run["id"], actor, "gate_approved", f"{gate['gate_code']} 通过：{step['title']} v{art['version']}（签批：{actor['name']}）", {"gate_id": gate["id"], "step_key": step["step_key"], "artifact_id": art["id"], "sha256": art["sha256"], "comment": comment})
                    if gate["gate_code"] == "G-FINAL":
                        with conn:
                            conn.execute("UPDATE runs SET status='delivered', delivered_at=?, updated_at=? WHERE id=?", (now, now, run["id"]))
                            conn.execute("UPDATE projects SET status='delivered', updated_at=? WHERE id=?", (now, project_id))
                            self._event(conn, project_id, run["id"], actor, "delivered", "G-FINAL 通过，完整实施方案包发布（演示包，模板待提供）")
                    else:
                        if gate["gate_code"] == "G-RENDER" and kickoff["effect_mode"] == "separate_deliverable":
                            # effect is independent; do not alter mainline/run delivery state
                            self._event(conn, project_id, run["id"], actor, "effect_separately_approved", "效果图分支已单独批准（不并入主线成果包）")
                        else:
                            run = self._get_run(conn, project_id) or run
                            self._advance_after_approval(conn, project, kickoff, run, step, actor)
                else:
                    if gate["gate_code"] == "G-FINAL":
                        if target_step not in ("S1_DWG", "S2_QTO", "S3_COST", "S4_TEXT"):
                            raise ServiceError("成果包终审要求修改时，必须选择要回退的主线阶段（S1–S4）。", "target_required", 400)
                        with conn:
                            conn.execute(
                                "UPDATE gates SET status='changes_requested', signer_id=?, signer_name=?, comment=?, target_step=?, decided_at=? WHERE id=?",
                                (actor["id"], actor["name"], comment, target_step, now, gate["id"]),
                            )
                            conn.execute("UPDATE runs SET status='changes_requested', delivered_at=NULL, current_step=?, updated_at=? WHERE id=?", (target_step, now, run["id"]))
                            conn.execute("UPDATE projects SET status='active', updated_at=? WHERE id=?", (now, project_id))
                            target_order = MAINLINE_BY_KEY[target_step][3]
                            invalidated: list[str] = []
                            for row in conn.execute("SELECT * FROM steps WHERE run_id=? AND branch='main' AND order_index>=? ORDER BY order_index", (run["id"], target_order)).fetchall():
                                st = dict(row)
                                invalidated.append(st["step_key"])
                                if st["step_key"] == target_step:
                                    conn.execute("UPDATE steps SET status='changes_requested', blocked_reason=?, updated_at=? WHERE id=?", (comment, now, st["id"]))
                                else:
                                    conn.execute("UPDATE steps SET status='invalidated', updated_at=? WHERE id=?", (now, st["id"]))
                                conn.execute("UPDATE artifacts SET status='invalidated' WHERE run_id=? AND step_key=? AND status IN ('approved','candidate')", (run["id"], st["step_key"]))
                                conn.execute("UPDATE gates SET status='invalidated' WHERE step_id=? AND status IN ('approved','pending')", (st["id"],))
                            if target_step == "S1_DWG" and kickoff["effect_mode"] != "disabled":
                                for row in conn.execute("SELECT * FROM steps WHERE run_id=? AND step_key='ER_RENDER'", (run["id"],)).fetchall():
                                    conn.execute("UPDATE steps SET status='invalidated', updated_at=? WHERE id=?", (now, row["id"]))
                                    conn.execute("UPDATE artifacts SET status='invalidated' WHERE run_id=? AND step_key='ER_RENDER' AND status IN ('approved','candidate')", (run["id"],))
                                    conn.execute("UPDATE gates SET status='invalidated' WHERE step_id=? AND status IN ('approved','pending')", (row["id"],))
                                    invalidated.append("ER_RENDER")
                            self._event(conn, project_id, run["id"], actor, "final_rework_requested", f"G-FINAL 要求修改，回退到 {MAINLINE_BY_KEY[target_step][1]}；下游版本与签批失效：{'、'.join(invalidated)}", {"target_step": target_step, "invalidated": invalidated, "comment": comment})
                    else:
                        with conn:
                            conn.execute(
                                "UPDATE gates SET status='changes_requested', signer_id=?, signer_name=?, comment=?, decided_at=? WHERE id=?",
                                (actor["id"], actor["name"], comment, now, gate["id"]),
                            )
                            conn.execute("UPDATE artifacts SET status='superseded' WHERE id=?", (art["id"],))
                            conn.execute("UPDATE steps SET status='changes_requested', blocked_reason=?, updated_at=? WHERE id=?", (comment, now, step["id"]))
                            conn.execute("UPDATE runs SET status='changes_requested', current_step=?, updated_at=? WHERE id=?", (step["step_key"], now, run["id"]))
                            conn.execute("UPDATE projects SET status='active', updated_at=? WHERE id=?", (now, project_id))
                            self._event(conn, project_id, run["id"], actor, "changes_requested", f"{gate['gate_code']} 要求修改：{step['title']} v{art['version']}；意见：{comment}", {"gate_id": gate["id"], "step_key": step["step_key"], "comment": comment})
                return self.get_project(project_id)
            finally:
                conn.close()

    def regenerate_step(self, project_id: str, step_id: str, actor_id: str | None) -> dict[str, Any]:
        with self._lock:
            conn = self._connect()
            try:
                actor = self._actor(conn, actor_id)
                project = self._get_project(conn, project_id)
                kickoff = self._get_kickoff(conn, project_id)
                run = self._get_run(conn, project_id)
                if not run:
                    raise ServiceError("项目尚未启动。", "not_started", 409)
                step = _row(conn.execute("SELECT * FROM steps WHERE id=? AND run_id=?", (step_id, run["id"])).fetchone())
                if not step:
                    raise ServiceError("步骤不存在。", "not_found", 404)
                if step["status"] not in ("changes_requested", "blocked"):
                    raise ServiceError("只有被要求修改或施工图缺口受阻的步骤可以重新生成候选。", "not_regenerable", 409)
                if step["status"] == "blocked" and step["step_key"] != "S1_DWG":
                    raise ServiceError("只有 S1 施工图缺口可由演示适配器重新补齐。", "not_regenerable", 409)
                if step["gate_code"]:
                    self._require_role(actor, GATE_ROLES.get(step["gate_code"], ("project_owner",)), "重新生成候选成果")
                gate = conn.execute(
                    "SELECT comment FROM gates WHERE step_id=? AND status IN ('changes_requested','invalidated') ORDER BY created_at DESC, rowid DESC LIMIT 1",
                    (step_id,),
                ).fetchone()
                feedback = step.get("blocked_reason") or (gate["comment"] if gate else "")
                new_attempt = int(step["attempt_no"]) + 1
                with conn:
                    conn.execute(
                        "UPDATE steps SET attempt_no=?, status='pending', artifact_id=NULL, blocked_reason=NULL, updated_at=? WHERE id=?",
                        (new_attempt, utcnow(), step["id"]),
                    )
                    if step["status"] == "blocked":
                        self._event(conn, project_id, run["id"], actor, "demo_gap_repair_requested", "演示：根据缺口清单补齐施工图后重新送审", {"step_key": step["step_key"]})
                    else:
                        self._event(conn, project_id, run["id"], actor, "regenerate_requested", f"按上轮意见重新生成 {step['title']} 新版本", {"step_key": step["step_key"], "feedback": feedback})
                step = dict(conn.execute("SELECT * FROM steps WHERE id=?", (step_id,)).fetchone())
                run = self._get_run(conn, project_id) or run
                self._generate(conn, project, kickoff, run, step, actor, feedback)
                return self.get_project(project_id)
            finally:
                conn.close()

    # ------------------------------------------------------------------
    # artifact download
    # ------------------------------------------------------------------
    def artifact_download(self, artifact_id: str) -> dict[str, Any]:
        conn = self._connect()
        try:
            row = conn.execute("SELECT * FROM artifacts WHERE id=?", (artifact_id,)).fetchone()
            if not row:
                raise ServiceError("成果文件不存在。", "not_found", 404)
            art = dict(row)
            path = (self.data_dir / art["file_path"]).resolve()
            try:
                path.relative_to(self.data_dir)
            except ValueError as exc:
                raise ServiceError("文件路径越界。", "forbidden", 403) from exc
            if not path.exists():
                raise ServiceError("成果文件不存在或已丢失。", "file_missing", 404)
            return {"path": str(path), "file_name": art["file_name"], "media_type": art["media_type"], "sha256": art["sha256"], "size": path.stat().st_size}
        finally:
            conn.close()
