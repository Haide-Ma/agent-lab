"""只读知识库访问层（中昌设计智库）。

设计原则
--------
1. **只读**：打开数据库时强制 ``PRAGMA query_only=1``，任何写操作都会失败，
   从根上保证「AI 无权删除/覆盖」这条铁律。
2. **三级检索**：严格按 结构化过滤 → 关键词/编号 → 语义 的顺序累加打分，
   不做纯向量检索。
3. **可引用**：每条结果都带标准号/条文号/页码/相对路径，满足「必须给定位」的要求。
4. **零第三方依赖**：只用标准库 sqlite3 / struct / math，便于打包与离线运行。
"""

from __future__ import annotations

import contextlib
import math
import re
import sqlite3
import struct
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from agent.zhongchang.schema import DDL, FTS_DDL, SEED_STANDARDS_SQL
from agent.zhongchang.seed import CURRENT, DEPRECATED, SEED_STANDARDS

# 三级检索的贡献分：结构化只作「闸门」，关键词与语义在其上累加，
# 这样同一批候选里「既命中结构又命中关键词」的条目会排得更前。
# 刻意不做纯向量：没有任何一二级信号的条目不会被召回。
TIER_BASE = {"结构化": 0.4, "关键词": 0.6, "语义": 0.3}
MAX_SCORE = 1.5

# 展示标签优先级：取贡献最强的证据类型（关键词 > 语义 > 结构化）
TIER_PRIORITY = {"结构化": 1, "语义": 2, "关键词": 3}


# ---------------------------------------------------------------------------
# 引用对象
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Citation:
    """一条可引用的检索结果。

    ``render`` 输出的格式就是提示词里要求的引用骨架，便于模型直接照抄。
    """

    kind: str
    code: str = ""
    title: str = ""
    clause: str = ""
    page_no: int = 0
    locator: str = ""
    content: str = ""
    score: float = 0.0
    tier: str = ""
    status: str = ""
    replaced_by: str = ""
    source_path: str = ""
    entry_id: int = 0
    profession: str = ""
    region: str = ""

    def render(self, idx: int) -> str:
        """渲染成 ``[1] GB 50016-2014《…》第 5.3.1 条，第 12 页`` 的形式。"""
        head = ""
        if self.code:
            head += self.code
        if self.title:
            head += f"《{self.title}》"
        if not head:
            head = self.source_path or "(未命名资料)"

        tail: list[str] = []
        if self.clause:
            tail.append(f"第 {self.clause} 条")
        if self.page_no:
            tail.append(f"第 {self.page_no} 页")
        if self.locator and self.locator not in {"", str(self.page_no)}:
            tail.append(self.locator)

        line = f"[{idx}] {head}"
        if tail:
            # 「第 X 条，第 Y 页」直接贴名称，不再额外加逗号；其余定位信息用逗号连接
            joined = "，".join(tail)
            line += joined if joined.startswith("第") else "，" + joined

        notes: list[str] = []
        if self.status and self.status != CURRENT:
            note = f"状态：{self.status}"
            if self.replaced_by:
                note += f"，已被 {self.replaced_by} 替代"
            notes.append(note)
        if self.tier:
            notes.append(f"命中：{self.tier}")
        if notes:
            line += "（" + "；".join(notes) + "）"
        return line

    def as_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "code": self.code,
            "title": self.title,
            "clause": self.clause,
            "page_no": self.page_no,
            "locator": self.locator,
            "content": self.content,
            "score": round(self.score, 4),
            "tier": self.tier,
            "status": self.status,
            "replaced_by": self.replaced_by,
            "source_path": self.source_path,
            "entry_id": self.entry_id,
        }


def render_citations(items: Sequence[Citation]) -> str:
    """把一组引用渲染成多行文本。"""
    if not items:
        return "（无命中）"
    return "\n".join(c.render(i) for i, c in enumerate(items, start=1))


# ---------------------------------------------------------------------------
# 工具函数
# ---------------------------------------------------------------------------


def normalize_code(text: str) -> str:
    """把 ``GB 50016-2014`` / ``gb50016`` / ``GB-50016`` 统一成 ``GB50016``。"""
    return re.sub(r"[^0-9A-Za-z]", "", text or "").upper()


def _like(term: str) -> str:
    """构造 LIKE 模式，转义 % 和 _。"""
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _cosine(a: Sequence[float], b: Sequence[float]) -> float:
    if len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


# ---------------------------------------------------------------------------
# 主类
# ---------------------------------------------------------------------------


class KnowledgeBase:
    """只读知识库。

    Args:
        path: ``kb.sqlite3`` 路径。
        must_exist: 为 True 时文件不存在直接报错，避免静默创建空库。
    """

    def __init__(self, path: str | Path, *, must_exist: bool = True) -> None:
        self.path = Path(path)
        if must_exist and not self.path.exists():
            raise FileNotFoundError(f"知识库不存在：{self.path}")

        # as_uri() 会正确编码中文路径；配合 mode=ro 保证只读
        uri = self.path.resolve().as_uri() + "?mode=ro"
        self._con = sqlite3.connect(uri, uri=True, check_same_thread=False)
        self._con.row_factory = sqlite3.Row
        with contextlib.suppress(sqlite3.DatabaseError):
            self._con.execute("PRAGMA query_only=1")
        self._fts_ready = self._detect_fts()

    # -- 生命周期 ---------------------------------------------------------
    def close(self) -> None:
        self._con.close()

    def __enter__(self) -> KnowledgeBase:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _detect_fts(self) -> bool:
        try:
            row = self._con.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='entries_fts'"
            ).fetchone()
            return row is not None
        except sqlite3.DatabaseError:
            return False

    # -- 统计 -------------------------------------------------------------
    def counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for table in ("docs", "entries", "standards", "review_items"):
            try:
                out[table] = self._con.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
            except sqlite3.DatabaseError:
                out[table] = 0
        return out

    def _rows(self, sql: str, params: Iterable[Any] = ()) -> list[sqlite3.Row]:
        try:
            return list(self._con.execute(sql, tuple(params)))
        except sqlite3.DatabaseError:
            return []

    # -- 规范台账 ---------------------------------------------------------
    def search_standards(
        self,
        query: str = "",
        *,
        profession: str | None = None,
        region: str | None = None,
        limit: int = 10,
    ) -> list[Citation]:
        """查**现行有效**的标准/图集。

        空白 ``query`` 表示按专业/地区浏览。
        """
        where = ["COALESCE(active, 1) = 1", "status = ?"]
        params: list[Any] = [CURRENT]
        term = query.strip()
        name_pattern = _like(term) if term else ""

        if term:
            code = normalize_code(term)
            # 关键：只有归一化后确实含字母数字，才让编号参与匹配。
            # 否则 normalize_code("防火") == ""，_like("") 会退化成 LIKE '%'，把整表都捞出来。
            if code:
                where.append(
                    "(code LIKE ? ESCAPE '\\' OR code_base LIKE ? ESCAPE '\\' "
                    "OR name LIKE ? ESCAPE '\\')"
                )
                params.extend([_like(term), _like(code), name_pattern])
            else:
                where.append("name LIKE ? ESCAPE '\\'")
                params.append(name_pattern)
        if profession:
            where.append("profession = ?")
            params.append(profession)
        if region and region != "全国":
            where.append("(region = ? OR region = '全国')")
            params.append(region)

        # 名称命中优先于纯编号命中
        if term:
            order = (
                "ORDER BY CASE WHEN name LIKE ? ESCAPE '\\' THEN 0 ELSE 1 END, "
                "code_base, edition_year DESC"
            )
            params.append(name_pattern)
        else:
            order = "ORDER BY code_base, edition_year DESC"

        params.append(int(limit))
        sql = "SELECT * FROM standards WHERE " + " AND ".join(where) + " " + order + " LIMIT ?"
        return [self._std_to_citation(r) for r in self._rows(sql, params)]

    @staticmethod
    def _bigrams(text: str) -> set[str]:
        """中文友好的 2-gram 集合，用于名称相关度打分。"""
        cleaned = (text or "").strip()
        return {cleaned[i : i + 2] for i in range(len(cleaned) - 1)}

    def rank_standards(
        self,
        question: str,
        *,
        profession: str | None = None,
        region: str | None = None,
        limit: int = 4,
    ) -> list[Citation]:
        """按名称与问题的相关度给**现行有效**标准排序。

        用于问题里没有标准号的场景：整句 LIKE 通常命中不了，
        改用 2-gram 重合度打分，只返回真正有重合的条目。
        """
        where = ["COALESCE(active, 1) = 1", "status = ?"]
        params: list[Any] = [CURRENT]
        if profession:
            where.append("profession = ?")
            params.append(profession)
        if region and region != "全国":
            where.append("(region = ? OR region = '全国')")
            params.append(region)

        rows = self._rows("SELECT * FROM standards WHERE " + " AND ".join(where), params)
        q_grams = self._bigrams(question)
        if not q_grams:
            return []

        scored: list[tuple[float, sqlite3.Row]] = []
        for row in rows:
            name = row["name"] or ""
            n_grams = self._bigrams(name)
            if not n_grams:
                continue
            overlap = len(q_grams & n_grams) / len(n_grams)
            if name and name in question:
                overlap += 0.5
            if overlap > 0:
                scored.append((overlap, row))
        scored.sort(key=lambda x: x[0], reverse=True)
        return [self._std_to_citation(r) for _, r in scored[: max(1, limit)]]

    def check_standard_status(self, code: str) -> dict[str, Any]:
        """核验某个标准号/图集号的现行状态。

        Returns:
            ``{"query", "current": [Citation], "deprecated": [Citation], "verdict"}``

        ``verdict`` 取值：
        * ``现行有效``——只找到现行版本；
        * ``已废止``——只找到废止版本（附替代标准）；
        * ``存在多版本``——新旧都有，需按替代关系选取；
        * ``未收录``——台账里没有，提示需核对原文。
        """
        key = normalize_code(code)
        if not key:
            return {"query": code, "current": [], "deprecated": [], "verdict": "未收录"}

        rows = self._rows(
            "SELECT * FROM standards WHERE code_base = ? OR code LIKE ? ESCAPE '\\' "
            "ORDER BY edition_year DESC",
            (key, _like(code.strip())),
        )
        current = [self._std_to_citation(r) for r in rows if r["status"] == CURRENT]
        deprecated = [self._std_to_citation(r) for r in rows if r["status"] != CURRENT]

        if current and deprecated:
            verdict = "存在多版本"
        elif current:
            verdict = CURRENT
        elif deprecated:
            verdict = DEPRECATED
        else:
            verdict = "未收录"
        return {"query": code, "current": current, "deprecated": deprecated, "verdict": verdict}

    def _std_to_citation(self, row: sqlite3.Row) -> Citation:
        return Citation(
            kind="标准台账",
            code=row["code"],
            title=row["name"] or "",
            status=row["status"] or "",
            replaced_by=row["replaced_by"] or "",
            profession=row["profession"] or "",
            region=row["region"] or "",
            locator=row["note"] or "",
            tier="结构化",
            score=TIER_BASE["结构化"],
        )

    # -- 三级检索 ---------------------------------------------------------
    def three_tier_search(
        self,
        query: str,
        *,
        profession: str | None = None,
        region: str | None = None,
        doc_type: str | None = None,
        include_deprecated: bool = False,
        limit: int = 8,
    ) -> list[Citation]:
        """对已入库资料做三级检索。

        Args:
            query: 自然语言问题或标准号/条文号。
            include_deprecated: 是否包含已废止/隔离的资料（默认不包含，符合铁律）。
        """
        query = (query or "").strip()
        if not query:
            return []

        scores: dict[int, float] = {}
        label: dict[int, str] = {}
        # 真正被查询信号召回的条目（结构化只做闸门，不算召回）
        recalled: set[int] = set()

        def bump(entry_id: int, tier: str, value: float) -> None:
            scores[entry_id] = min(MAX_SCORE, scores.get(entry_id, 0.0) + value)
            if TIER_PRIORITY[tier] > TIER_PRIORITY.get(label.get(entry_id, ""), 0):
                label[entry_id] = tier

        # ---- 第 1 级：结构化过滤（闸门，只圈定候选范围）----------------
        doc_where = ["COALESCE(d.deleted_at, '') = ''"]
        doc_params: list[Any] = []
        if not include_deprecated:
            doc_where.append("COALESCE(d.isolated, 0) = 0")
            doc_where.append("d.status != ?")
            doc_params.append(DEPRECATED)
        if profession:
            doc_where.append("d.profession = ?")
            doc_params.append(profession)
        if region and region != "全国":
            doc_where.append("(d.region = ? OR d.region = '全国')")
            doc_params.append(region)
        if doc_type:
            doc_where.append("d.doc_type = ?")
            doc_params.append(doc_type)

        # 查询里带标准号/图集号时，编号命中本身就是一种结构化召回
        code_key = normalize_code(query)
        code_where = list(doc_where)
        code_params = list(doc_params)
        if code_key and len(code_key) >= 4:
            code_where.append("d.code_base LIKE ? ESCAPE '\\'")
            code_params.append(_like(code_key))

        allowed_sql = (
            "SELECT e.id AS entry_id FROM entries e JOIN docs d ON d.id = e.doc_id "
            "WHERE " + " AND ".join(doc_where) + " LIMIT 500"
        )
        allowed = {row["entry_id"] for row in self._rows(allowed_sql, doc_params)}
        if code_key and len(code_key) >= 4:
            code_sql = (
                "SELECT e.id AS entry_id FROM entries e JOIN docs d ON d.id = e.doc_id "
                "WHERE " + " AND ".join(code_where)
            )
            for row in self._rows(code_sql, code_params):
                bump(row["entry_id"], "结构化", TIER_BASE["结构化"])
                recalled.add(row["entry_id"])

        # 通过闸门的候选先记上结构化基础分（但不会单独构成召回）
        for entry_id in allowed:
            bump(entry_id, "结构化", TIER_BASE["结构化"])

        # ---- 第 2 级：关键词 / 编号（FTS5 trigram，短词降级 LIKE）----
        for entry_id in self._keyword_hits(query, doc_where, doc_params):
            if entry_id in allowed:
                bump(entry_id, "关键词", TIER_BASE["关键词"])
                recalled.add(entry_id)

        # ---- 第 3 级：语义（只在闸门内做补充，不做纯向量召回）--------
        if allowed:
            for entry_id, sim in self._semantic_hits(query, sorted(allowed)):
                if entry_id in allowed and sim > 0.15:
                    bump(entry_id, "语义", TIER_BASE["语义"] * sim)
                    recalled.add(entry_id)

        if not recalled:
            return []

        ordered = sorted(
            ((eid, scores[eid]) for eid in recalled), key=lambda kv: kv[1], reverse=True
        )[:limit]
        return [
            self._entry_to_citation(eid, score, label.get(eid, "结构化")) for eid, score in ordered
        ]

    def _keyword_hits(self, query: str, doc_where: list[str], doc_params: list[Any]) -> list[int]:
        """关键词命中；trigram 至少需要 3 个字符，短词走 LIKE。"""
        limit = 60
        if self._fts_ready and len(query) >= 3:
            safe = query.replace('"', '""')
            sql = (
                "SELECT e.id AS entry_id FROM entries_fts f "
                "JOIN entries e ON e.id = f.rowid "
                "JOIN docs d ON d.id = e.doc_id "
                "WHERE entries_fts MATCH ? AND " + " AND ".join(doc_where) + " LIMIT ?"
            )
            rows = self._rows(sql, [f'"{safe}"', *doc_params, limit])
            if rows:
                return [r["entry_id"] for r in rows]

        # 降级：LIKE 检索（同时覆盖太短的查询）
        sql = (
            "SELECT e.id AS entry_id FROM entries e JOIN docs d ON d.id = e.doc_id "
            "WHERE (e.content LIKE ? ESCAPE '\\' OR e.heading LIKE ? ESCAPE '\\' "
            "OR e.clause LIKE ? ESCAPE '\\') AND " + " AND ".join(doc_where) + " LIMIT ?"
        )
        pattern = _like(query)
        rows = self._rows(sql, [pattern, pattern, pattern, *doc_params, limit])
        return [r["entry_id"] for r in rows]

    def _semantic_hits(self, query: str, candidate_ids: list[int]) -> list[tuple[int, float]]:
        """对候选条目做向量相似度（没有向量数据时返回空）。"""
        rows = self._rows(
            "SELECT entry_id, dim, vec FROM vectors WHERE entry_id IN ("
            + ",".join("?" * len(candidate_ids))
            + ")",
            candidate_ids,
        )
        if not rows:
            return []
        qvec = _hash_embedding(query, rows[0]["dim"])
        out: list[tuple[int, float]] = []
        for row in rows:
            try:
                vec = struct.unpack(f"<{row['dim']}f", row["vec"])
            except (struct.error, TypeError):
                continue
            out.append((row["entry_id"], _cosine(qvec, vec)))
        return out

    def _entry_to_citation(self, entry_id: int, score: float, tier: str) -> Citation:
        rows = self._rows(
            "SELECT e.*, d.title AS doc_title, d.code_base, d.standard_name, d.profession, "
            "d.region, d.status AS doc_status, d.source_path, d.page_count "
            "FROM entries e JOIN docs d ON d.id = e.doc_id WHERE e.id = ?",
            (entry_id,),
        )
        if not rows:
            return Citation(kind="条文", entry_id=entry_id, score=score, tier=tier)
        r = rows[0]
        return Citation(
            kind="条文",
            code=r["code_base"] or "",
            title=r["doc_title"] or r["standard_name"] or "",
            clause=r["clause"] or "",
            page_no=int(r["page_no"] or 0),
            locator=r["locator"] or "",
            content=(r["content"] or "")[:400],
            score=score,
            tier=tier,
            status=r["doc_status"] or "",
            source_path=r["source_path"] or "",
            entry_id=entry_id,
            profession=r["profession"] or "",
            region=r["region"] or "",
        )

    def get_entry(self, entry_id: int) -> Citation | None:
        """按 id 取单条条文（用于查看引用原文）。"""
        c = self._entry_to_citation(entry_id, 1.0, "结构化")
        return c if c.title else None

    # -- 审核中心 ---------------------------------------------------------
    def review_queue(self, *, status: str = "待处理", limit: int = 20) -> list[dict[str, Any]]:
        rows = self._rows(
            "SELECT id, kind, severity, title, detail, status, created_at "
            "FROM review_items WHERE status = ? ORDER BY created_at DESC LIMIT ?",
            (status, limit),
        )
        return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# 向量化（与桌面版一致的 768 维特征哈希，避免引入 numpy/onnx）
# ---------------------------------------------------------------------------


def _hash_embedding(text: str, dim: int = 768) -> tuple[float, ...]:
    """把文本哈希到固定维度的稀疏向量，仅用于语义补充分。"""
    vec = [0.0] * dim
    tokens = [t for t in re.split(r"[\s,，。；;：:、（）()\[\]]+", text) if t]
    for tok in tokens:
        h = hash(tok) & 0xFFFFFFFF
        idx = h % dim
        sign = 1.0 if (h >> 16) & 1 else -1.0
        vec[idx] += sign
    return tuple(vec)


# ---------------------------------------------------------------------------
# 建库 / 默认实例
# ---------------------------------------------------------------------------


def build_seed_db(path: str | Path, *, overwrite: bool = False) -> Path:
    """用内置的 46 条基线建一个最小可用库（不含资料，只有台账）。

    用于离线自检与演示；真实资料库请把 ``ZC_KB_PATH`` 指向桌面版导出的
    ``kb.sqlite3`` 的副本。
    """
    p = Path(path)
    if p.exists() and not overwrite:
        return p
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.exists():
        p.unlink()

    con = sqlite3.connect(str(p))
    try:
        con.executescript(DDL)
        with contextlib.suppress(sqlite3.DatabaseError):
            # 当前 SQLite 不支持 trigram 时会失败，检索会自动降级为 LIKE
            con.executescript(FTS_DDL)
        now = datetime.now().isoformat(timespec="seconds")
        for code, base, year, name, prof, status, replaced, note in SEED_STANDARDS:
            con.execute(
                SEED_STANDARDS_SQL, (code, base, year, name, prof, status, replaced, note, now, now)
            )
        con.execute(
            "INSERT OR REPLACE INTO meta(key, value) "
            "VALUES ('schema_version', '1'), ('seeded_at', ?)",
            (now,),
        )
        con.commit()
    finally:
        con.close()
    return p


def default_kb_path() -> Path:
    """默认知识库路径：工作区 ``.tools/zc-kb/kb.sqlite3``（可用环境变量覆盖）。"""
    import os

    env = os.getenv("ZC_KB_PATH")
    if env:
        return Path(env)
    root = Path(__file__).resolve().parents[3]
    return root / ".tools" / "zc-kb" / "kb.sqlite3"


def open_kb(path: str | Path | None = None) -> KnowledgeBase:
    """打开知识库；默认库不存在时自动用内置基线建库。"""
    target = Path(path) if path else default_kb_path()
    if not target.exists():
        build_seed_db(target)
    return KnowledgeBase(target)


__all__ = [
    "Citation",
    "KnowledgeBase",
    "build_seed_db",
    "default_kb_path",
    "open_kb",
    "normalize_code",
    "render_citations",
]
