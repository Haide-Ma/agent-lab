"""SQLite schema and seed data for the V0.3.0 local MVP.

Only the Python standard library is used. The schema is deliberately small
and focused on the corrected mainline: kickoff → drawings → quantity → cost
→ text → package, plus the independent effect branch. Module-specific ledger
concepts are represented by the step/artifact/review tables and are documented
in docs/ARCHITECTURE.md.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_id(prefix: str) -> str:
    import uuid

    return f"{prefix}_{uuid.uuid4().hex[:16]}"


def json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 30000")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    role TEXT NOT NULL,
    title TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL,
    owner_id TEXT NOT NULL REFERENCES users(id),
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS kickoff_cards (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id),
    version_no INTEGER NOT NULL DEFAULT 1,
    status TEXT NOT NULL,
    scope TEXT NOT NULL,
    template_ref TEXT NOT NULL,
    effect_mode TEXT NOT NULL,
    scheme_json TEXT NOT NULL,
    protected_json TEXT NOT NULL,
    content_hash TEXT,
    confirmed_by TEXT,
    confirmed_at TEXT,
    created_at TEXT NOT NULL,
    UNIQUE(project_id, version_no)
);

CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL UNIQUE REFERENCES projects(id),
    kickoff_id TEXT NOT NULL REFERENCES kickoff_cards(id),
    status TEXT NOT NULL,
    current_step TEXT,
    started_at TEXT NOT NULL,
    delivered_at TEXT,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS steps (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES runs(id),
    branch TEXT NOT NULL,
    step_key TEXT NOT NULL,
    title TEXT NOT NULL,
    order_index INTEGER NOT NULL,
    attempt_no INTEGER NOT NULL DEFAULT 1,
    status TEXT NOT NULL,
    gate_code TEXT,
    artifact_id TEXT,
    blocked_reason TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(run_id, step_key)
);

CREATE TABLE IF NOT EXISTS artifacts (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id),
    run_id TEXT NOT NULL REFERENCES runs(id),
    step_key TEXT NOT NULL,
    branch TEXT NOT NULL,
    artifact_type TEXT NOT NULL,
    version INTEGER NOT NULL,
    status TEXT NOT NULL,
    file_name TEXT NOT NULL,
    file_path TEXT NOT NULL,
    media_type TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    summary TEXT NOT NULL,
    data_json TEXT NOT NULL,
    produced_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(run_id, step_key, version)
);

CREATE TABLE IF NOT EXISTS gates (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES runs(id),
    step_id TEXT NOT NULL REFERENCES steps(id),
    gate_code TEXT NOT NULL,
    status TEXT NOT NULL,
    subject_artifact_id TEXT NOT NULL REFERENCES artifacts(id),
    subject_sha256 TEXT NOT NULL,
    signer_id TEXT,
    signer_name TEXT,
    comment TEXT NOT NULL DEFAULT '',
    target_step TEXT,
    created_at TEXT NOT NULL,
    decided_at TEXT
);

CREATE TABLE IF NOT EXISTS expert_reviews (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES runs(id),
    step_id TEXT NOT NULL REFERENCES steps(id),
    artifact_id TEXT NOT NULL REFERENCES artifacts(id),
    expert_code TEXT NOT NULL,
    expert_name TEXT NOT NULL,
    discipline TEXT NOT NULL,
    verdict TEXT NOT NULL,
    summary TEXT NOT NULL,
    findings_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS standards (
    id TEXT PRIMARY KEY,
    code TEXT NOT NULL,
    title TEXT NOT NULL,
    category TEXT NOT NULL,
    version TEXT NOT NULL,
    status TEXT NOT NULL,
    effective_date TEXT,
    content_md TEXT NOT NULL,
    created_by TEXT,
    created_at TEXT NOT NULL,
    published_by TEXT,
    published_at TEXT,
    supersedes_id TEXT
);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id TEXT,
    run_id TEXT,
    actor_id TEXT,
    actor_name TEXT,
    event_type TEXT NOT NULL,
    message TEXT NOT NULL,
    payload_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_steps_run ON steps(run_id);
CREATE INDEX IF NOT EXISTS idx_artifacts_run ON artifacts(run_id, step_key, version);
CREATE INDEX IF NOT EXISTS idx_gates_step ON gates(step_id, created_at);
CREATE INDEX IF NOT EXISTS idx_reviews_artifact ON expert_reviews(artifact_id);
CREATE INDEX IF NOT EXISTS idx_events_project ON events(project_id, id);
CREATE INDEX IF NOT EXISTS idx_standards_code ON standards(code, status);
"""


USERS = [
    ("u_owner", "张工", "project_owner", "项目负责人"),
    ("u_reviewer", "李工", "discipline_reviewer", "专业校审"),
    ("u_qty", "赵工", "qty_lead", "算量负责人"),
    ("u_cost", "王工", "cost_lead", "造价负责人"),
    ("u_standards", "陈工", "standards_admin", "标准管理员"),
    ("u_admin", "周工", "admin", "平台管理员"),
]

DEFAULT_PROTECTED = [
    {"key": "site_layout", "label": "总图布局", "locked": True},
    {"key": "gate_positions", "label": "门位", "locked": True},
    {"key": "external_roads", "label": "外部道路", "locked": True},
    {"key": "rivers", "label": "河道", "locked": True},
    {"key": "high_voltage", "label": "高压线", "locked": True},
]

DEFAULT_SCHEME = {
    "scheme_name": "滨河示范楼方案设计 V1",
    "scheme_summary": "一栋 6 层框架结构示范楼，方案设计已确定总图布局、门位及周边现状边界。",
    "design_org": "演示设计团队",
    "floors": 6,
    "footprint_area": 1260.0,
    "gfa": 7560.0,
    "structure_type": "框架结构",
    "gaps": [],
}

GAP_OPTIONS = [
    "建筑节点详图不完整",
    "结构计算书缺失",
    "给排水系统图缺失",
    "暖通防排烟系统图缺失",
    "电气配电系统图缺失",
    "门窗表/设备材料表不完整",
]

EFFECT_MODES = {
    "parallel_in_package": "并行入包",
    "separate_deliverable": "单独交付",
    "disabled": "不启用",
}

SEED_STANDARDS = [
    (
        "std_dwg_depth",
        "STD-DWG-DEPTH",
        "施工图深度清单（演示版）",
        "图纸深度清单",
        "v0.1-demo",
        "published",
        "2026-12-30",
        "演示用施工图深度清单：建筑、结构、给排水、暖通、电气专业图纸与说明/计算书/表格需齐全，达到可算量深度。正式清单待业务确认。",
        "u_standards",
    ),
    (
        "std_qto_rules",
        "STD-QTO-RULES",
        "工程算量规则（演示版）",
        "算量规则",
        "v0.1-demo",
        "published",
        "2026-12-30",
        "演示用算量规则：按建筑面积、基底面积等方案参数推导清单量，仅用于验证流程，不作为工程依据。",
        "u_standards",
    ),
    (
        "std_cost_basis",
        "STD-COST-BASIS",
        "造价口径（演示版）",
        "计价口径",
        "v0.1-demo",
        "published",
        "2026-12-30",
        "演示用计价口径：量价分离、确定性复算、列缺项；演示费率不是正式定额或信息价，不做结算。",
        "u_standards",
    ),
    (
        "std_review_panel",
        "STD-REVIEW-PANEL",
        "专业评审 panel 模板（演示版）",
        "评审清单",
        "v0.1-demo",
        "published",
        "2026-12-30",
        "建筑评审演示 panel：建筑、结构、给排水、暖通、电气、造价；专家意见按独立结构记录，G-DWG 保留人工签审。",
        "u_standards",
    ),
    (
        "std_impl_template",
        "STD-IMPL-TEMPLATE",
        "实施方案模板（待提供）",
        "实施方案模板",
        "v0.0-draft",
        "draft",
        "",
        "模板章节、字段、版式、签字页与文件格式待用户提供；当前不发布为正式标准。",
        "u_standards",
    ),
]


def init_db(db_path: Path) -> None:
    conn = connect(db_path)
    try:
        conn.executescript(SCHEMA)
        with conn:
            for user_id, name, role, title in USERS:
                conn.execute(
                    "INSERT OR IGNORE INTO users(id, name, role, title, active) VALUES(?,?,?,?,1)",
                    (user_id, name, role, title),
                )
            count = conn.execute("SELECT COUNT(*) AS n FROM standards").fetchone()["n"]
            if count == 0:
                now = utcnow()
                for item in SEED_STANDARDS:
                    (
                        sid,
                        code,
                        title,
                        category,
                        version,
                        status,
                        effective,
                        content,
                        created_by,
                    ) = item
                    conn.execute(
                        """INSERT INTO standards
                           (id, code, title, category, version, status, effective_date,
                            content_md, created_by, created_at, published_by, published_at)
                           VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (
                            sid,
                            code,
                            title,
                            category,
                            version,
                            status,
                            effective or None,
                            content,
                            created_by,
                            now,
                            created_by if status == "published" else None,
                            now if status == "published" else None,
                        ),
                    )
    finally:
        conn.close()

