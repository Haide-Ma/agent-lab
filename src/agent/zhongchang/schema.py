"""知识库表结构。

与原桌面版 ``app/core/db.py`` 的 DDL 保持一致（只保留智能体检索需要的表），
这样同一份 ``kb.sqlite3`` 既可以被原 EXE 使用，也可以被本智能体只读检索。

设计要点：
* ``entries_fts`` 用 trigram 分词，中文关键词/标准号都能命中；
* 若当前 SQLite 不支持 trigram，``kb.py`` 会自动降级为 LIKE 查询；
* ``vectors`` 存 768 维 float32，用于第三级语义检索。
"""

from __future__ import annotations

DDL = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);

CREATE TABLE IF NOT EXISTS docs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    uid TEXT UNIQUE NOT NULL,
    title TEXT NOT NULL,
    source_path TEXT DEFAULT '',
    source_type TEXT DEFAULT '',
    file_hash TEXT DEFAULT '',
    file_size INTEGER DEFAULT 0,
    doc_no TEXT DEFAULT '',
    code_base TEXT DEFAULT '',
    edition_year INTEGER DEFAULT 0,
    standard_name TEXT DEFAULT '',
    profession TEXT DEFAULT '综合',
    region TEXT DEFAULT '全国',
    doc_type TEXT DEFAULT '设计规范',
    status TEXT DEFAULT '待核验',
    is_mandatory INTEGER DEFAULT 0,
    summary TEXT DEFAULT '',
    keywords TEXT DEFAULT '',
    page_count INTEGER DEFAULT 0,
    char_count INTEGER DEFAULT 0,
    ocr_conf REAL DEFAULT 0,
    quality INTEGER DEFAULT 100,
    review_state TEXT DEFAULT '已通过',
    isolated INTEGER DEFAULT 0,
    importer TEXT DEFAULT '',
    imported_at TEXT DEFAULT '',
    updated_at TEXT DEFAULT '',
    deleted_at TEXT DEFAULT '',
    deleted_reason TEXT DEFAULT '',
    notes TEXT DEFAULT '',
    origin_ids TEXT DEFAULT '',
    meta_json TEXT DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_docs_code ON docs(code_base);
CREATE INDEX IF NOT EXISTS idx_docs_prof ON docs(profession, status, isolated, deleted_at);

CREATE TABLE IF NOT EXISTS entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    doc_id INTEGER NOT NULL REFERENCES docs(id) ON DELETE CASCADE,
    seq INTEGER DEFAULT 0,
    clause TEXT DEFAULT '',
    heading TEXT DEFAULT '',
    content TEXT NOT NULL,
    page_no INTEGER DEFAULT 0,
    locator TEXT DEFAULT '',
    char_count INTEGER DEFAULT 0,
    flags TEXT DEFAULT '',
    dup_of INTEGER DEFAULT 0,
    simhash INTEGER DEFAULT 0,
    norm_hash TEXT DEFAULT '',
    review_state TEXT DEFAULT '已通过',
    created_at TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_entries_doc ON entries(doc_id);
CREATE INDEX IF NOT EXISTS idx_entries_clause ON entries(doc_id, clause);

CREATE TABLE IF NOT EXISTS vectors (
    entry_id INTEGER PRIMARY KEY REFERENCES entries(id) ON DELETE CASCADE,
    dim INTEGER NOT NULL,
    vec BLOB NOT NULL
);

CREATE TABLE IF NOT EXISTS standards (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL,
    code_base TEXT NOT NULL,
    edition_year INTEGER DEFAULT 0,
    name TEXT DEFAULT '',
    profession TEXT DEFAULT '',
    region TEXT DEFAULT '全国',
    status TEXT DEFAULT '现行有效',
    replaced_by TEXT DEFAULT '',
    source TEXT DEFAULT '内置核验库',
    note TEXT DEFAULT '',
    active INTEGER DEFAULT 1,
    created_at TEXT DEFAULT '',
    updated_at TEXT DEFAULT '',
    UNIQUE(code, edition_year)
);
CREATE INDEX IF NOT EXISTS idx_std_base ON standards(code_base);

CREATE TABLE IF NOT EXISTS review_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    severity TEXT DEFAULT '中',
    title TEXT NOT NULL,
    detail TEXT DEFAULT '',
    doc_id INTEGER DEFAULT 0,
    entry_id INTEGER DEFAULT 0,
    payload TEXT DEFAULT '{}',
    status TEXT DEFAULT '待处理',
    resolution TEXT DEFAULT '',
    created_at TEXT DEFAULT '',
    resolved_at TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_review_status ON review_items(status, kind, created_at);

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT DEFAULT '',
    action TEXT NOT NULL,
    target TEXT DEFAULT '',
    detail TEXT DEFAULT ''
);
"""

# FTS5 单独建：部分 SQLite 构建不带 trigram，失败时由 kb.py 降级
FTS_DDL = """
CREATE VIRTUAL TABLE IF NOT EXISTS entries_fts USING fts5(
    content, heading, keywords, tokenize='trigram'
);
"""

SEED_STANDARDS_SQL = """
INSERT OR IGNORE INTO standards
    (code, code_base, edition_year, name, profession, region, status,
     replaced_by, source, note, active, created_at, updated_at)
VALUES (?, ?, ?, ?, ?, '全国', ?, ?, '内置核验库', ?, 1, ?, ?);
"""
