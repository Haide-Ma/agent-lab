"""「中昌设计智库」知识库层测试：全部离线，用临时 SQLite。

覆盖点：
* 46 条基线的完整性与幂等性
* 台账检索只返回现行有效、已废止资料默认隔离
* 版本核验的四种结论（现行 / 已废止 / 多版本 / 未收录）
* 三级检索的累加打分与排序（结构化作闸门，关键词/语义在其上累加）
* 知识库确实只读（PRAGMA query_only）
"""

from __future__ import annotations

import sqlite3
import struct
from pathlib import Path

import pytest

from agent.zhongchang.kb import (
    TIER_BASE,
    Citation,
    KnowledgeBase,
    _hash_embedding,
    build_seed_db,
    normalize_code,
    render_citations,
)
from agent.zhongchang.seed import CURRENT, DEPRECATED, SEED_STANDARDS

# ---------------------------------------------------------------------------
# 夹具：建一个带资料的最小库
# ---------------------------------------------------------------------------


@pytest.fixture
def zc_db(workdir: Path) -> Path:
    """内置 46 条基线 + 2 份资料（1 现行 / 1 废止）+ 3 条条文。"""
    db = workdir / "kb.sqlite3"
    build_seed_db(db, overwrite=True)

    con = sqlite3.connect(str(db))
    con.execute(
        "INSERT INTO docs (uid,title,source_path,code_base,standard_name,profession,region,"
        "doc_type,status,page_count,isolated,deleted_at) VALUES "
        "('u1','建筑设计防火规范（2018年版）','01_企业知识库/规范/GB50016-2014.pdf',"
        "'GB50016','建筑设计防火规范（2018年版）','消防','全国','设计规范','现行有效',120,0,'')"
    )
    con.execute(
        "INSERT INTO docs (uid,title,source_path,code_base,standard_name,profession,region,"
        "doc_type,status,page_count,isolated,deleted_at) VALUES "
        "('u2','建筑设计防火规范（2006年版）','01_企业知识库/规范/GB50016-2006.pdf',"
        "'GB50016','建筑设计防火规范（2006年版）','消防','全国','设计规范','已废止',100,1,'')"
    )
    con.execute(
        "INSERT INTO docs (uid,title,source_path,code_base,standard_name,profession,region,"
        "doc_type,status,page_count,isolated,deleted_at) VALUES "
        "('u3','结构设计笔记','02_工程项目库/某项目/设计笔记.md',"
        "'','结构设计笔记','结构','甘南州','个人经验','现行有效',8,0,'')"
    )

    entries = [
        # (doc_id, seq, clause, heading, content, page, locator)
        (1, 1, "5.3.1", "防火分区", "防火分区最大允许建筑面积应符合本条规定。", 12, "表 5.3.1"),
        (1, 2, "5.3.2", "防火分区划分", "防火分区的划分应按建筑高度与耐火等级确定。", 13, ""),
        (2, 1, "5.1.1", "防火分区", "旧版：防火分区应满足本节要求。", 5, ""),
        (3, 1, "1", "抗震等级", "高层建筑抗震等级按设防烈度与结构类型确定。", 3, ""),
    ]
    for doc_id, seq, clause, heading, content, page, locator in entries:
        con.execute(
            "INSERT INTO entries (doc_id,seq,clause,heading,content,page_no,locator,char_count) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (doc_id, seq, clause, heading, content, page, locator, len(content)),
        )

    # FTS 索引（rowid 与 entries.id 对齐）
    con.execute(
        "INSERT INTO entries_fts(rowid, content, heading, keywords) "
        "SELECT id, content, heading, '' FROM entries"
    )

    # 给条文 4（结构笔记）写一个与「疏散距离」语义向量一致的特征向量
    vec = _hash_embedding("疏散距离")
    con.execute(
        "INSERT INTO vectors (entry_id, dim, vec) VALUES (?,?,?)",
        (4, len(vec), struct.pack(f"<{len(vec)}f", *vec)),
    )
    con.commit()
    con.close()
    return db


@pytest.fixture
def kb(zc_db: Path) -> KnowledgeBase:
    with KnowledgeBase(zc_db) as instance:
        yield instance


# ---------------------------------------------------------------------------
# 种子数据
# ---------------------------------------------------------------------------


class TestSeed:
    def test_has_46_entries(self):
        assert len(SEED_STANDARDS) == 46

    def test_all_rows_are_8_tuples(self):
        assert all(len(row) == 8 for row in SEED_STANDARDS)

    def test_no_duplicate_code_and_year(self):
        keys = [(row[0], row[2]) for row in SEED_STANDARDS]
        assert len(keys) == len(set(keys))

    def test_status_values_are_known(self):
        assert {row[5] for row in SEED_STANDARDS} <= {CURRENT, DEPRECATED}

    def test_deprecated_rows_carry_replacement(self):
        for code, _base, _year, _name, _prof, status, replaced, _note in SEED_STANDARDS:
            if status == DEPRECATED:
                assert replaced, f"{code} 已废止但没有替代标准"

    def test_current_rows_have_no_replacement(self):
        for code, _base, _year, _name, _prof, status, replaced, _note in SEED_STANDARDS:
            if status == CURRENT:
                assert replaced == "", f"{code} 现行却填了替代标准"

    def test_build_seed_db_is_idempotent(self, workdir: Path):
        db = workdir / "x.sqlite3"
        p1 = build_seed_db(db)
        p2 = build_seed_db(db)  # 已存在时不应重建
        assert p1 == p2
        with KnowledgeBase(db) as kb:
            assert kb.counts()["standards"] == 46


# ---------------------------------------------------------------------------
# 工具函数
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("GB 50016-2014", "GB500162014"),
        ("gb50016", "GB50016"),
        ("GB-50016", "GB50016"),
        ("22G101-1", "22G1011"),
        (" GB 50016 ", "GB50016"),
        ("防火", ""),
        ("", ""),
    ],
)
def test_normalize_code(raw: str, expected: str):
    assert normalize_code(raw) == expected


# ---------------------------------------------------------------------------
# 规范台账
# ---------------------------------------------------------------------------


class TestStandards:
    def test_only_current_returned(self, kb: KnowledgeBase):
        codes = [c.code for c in kb.search_standards("防火", limit=20)]
        assert "GB 50016-2006" not in codes
        assert "GB 50016-2014" in codes
        assert all(c.status == CURRENT for c in kb.search_standards(limit=30))

    def test_search_by_name(self, kb: KnowledgeBase):
        codes = [c.code for c in kb.search_standards("防火", limit=10)]
        assert "GB 50016-2014" in codes
        assert "22G101-1" not in codes  # 名称不含「防火」

    def test_search_by_code(self, kb: KnowledgeBase):
        hits = kb.search_standards("GB 50016", limit=10)
        assert [c.code for c in hits] == ["GB 50016-2014"]

    def test_search_by_code_is_normalized(self, kb: KnowledgeBase):
        for raw in ("gb50016", "GB-50016", " GB 50016 "):
            assert kb.search_standards(raw, limit=5)[0].code == "GB 50016-2014"

    def test_search_atlas_code(self, kb: KnowledgeBase):
        codes = [c.code for c in kb.search_standards("22G101", limit=10)]
        assert codes == ["22G101-1", "22G101-2", "22G101-3"]

    def test_filter_by_profession(self, kb: KnowledgeBase):
        hits = kb.search_standards(profession="消防", limit=30)
        assert hits
        assert all(c.profession == "消防" for c in hits)

    def test_empty_query_browses(self, kb: KnowledgeBase):
        assert len(kb.search_standards(limit=5)) == 5

    def test_no_hit_returns_empty(self, kb: KnowledgeBase):
        assert kb.search_standards("GB 99999-2099") == []


class TestCheckStatus:
    def test_current(self, kb: KnowledgeBase):
        r = kb.check_standard_status("22G101-1")
        assert r["verdict"] == CURRENT
        assert [c.code for c in r["current"]] == ["22G101-1"]
        assert r["deprecated"] == []

    def test_deprecated_with_replacement(self, kb: KnowledgeBase):
        r = kb.check_standard_status("16G101-1")
        assert r["verdict"] == DEPRECATED
        assert r["deprecated"][0].replaced_by == "22G101-1"

    def test_multiple_versions(self, kb: KnowledgeBase):
        r = kb.check_standard_status("GB 50016")
        assert r["verdict"] == "存在多版本"
        assert r["current"][0].code == "GB 50016-2014"
        assert r["deprecated"][0].code == "GB 50016-2006"

    def test_unknown(self, kb: KnowledgeBase):
        r = kb.check_standard_status("GB 99999-2099")
        assert r["verdict"] == "未收录"
        assert r["current"] == [] and r["deprecated"] == []

    def test_empty_input(self, kb: KnowledgeBase):
        assert kb.check_standard_status("")["verdict"] == "未收录"


class TestRankStandards:
    def test_garage_question_ranks_garage_code_first(self, kb: KnowledgeBase):
        hits = kb.rank_standards("汽车库的防火分区最大允许面积是多少？", limit=3)
        assert hits
        assert hits[0].code == "GB 50067-2014"

    def test_ranking_respects_profession(self, kb: KnowledgeBase):
        hits = kb.rank_standards("混凝土 抗震", profession="结构", limit=5)
        assert hits
        assert all(c.profession == "结构" for c in hits)

    def test_blank_question_returns_empty(self, kb: KnowledgeBase):
        assert kb.rank_standards("") == []


# ---------------------------------------------------------------------------
# 三级检索
# ---------------------------------------------------------------------------


class TestThreeTierSearch:
    def test_keyword_hit_wins_over_structured_only(self, kb: KnowledgeBase):
        hits = kb.three_tier_search("防火分区")
        assert hits
        # 第 1 条应是既被结构化命中、又被关键词命中的条文
        assert hits[0].tier == "关键词"
        assert hits[0].clause in {"5.3.1", "5.3.2"}
        assert hits[0].score == pytest.approx(TIER_BASE["结构化"] + TIER_BASE["关键词"])

    def test_citation_carries_page_and_clause(self, kb: KnowledgeBase):
        top = kb.three_tier_search("防火分区")[0]
        assert top.page_no > 0
        assert top.clause
        rendered = top.render(1)
        assert "[1]" in rendered
        assert "第" in rendered and "页" in rendered

    def test_deprecated_doc_isolated_by_default(self, kb: KnowledgeBase):
        hits = kb.three_tier_search("防火分区", limit=20)
        assert all(h.page_no != 5 for h in hits), "已废止/隔离资料的条文不应出现"

    def test_include_deprecated_flag(self, kb: KnowledgeBase):
        hits = kb.three_tier_search("防火分区", include_deprecated=True, limit=20)
        assert any(h.page_no == 5 for h in hits)

    def test_semantic_boost_ranks_vector_match_first(self, kb: KnowledgeBase):
        # 「疏散距离」在条文正文里不存在，但有对应向量：应只靠结构化+语义命中
        hits = kb.three_tier_search("疏散距离")
        assert hits
        assert hits[0].entry_id == 4
        assert hits[0].tier == "语义"
        assert hits[0].score > TIER_BASE["结构化"]

    def test_no_pure_vector_recall(self, kb: KnowledgeBase):
        """没有任何一二级信号的条目不能被召回（铁律：不做纯向量）。"""
        assert kb.three_tier_search("完全无关的词汇组合") == []

    def test_empty_query(self, kb: KnowledgeBase):
        assert kb.three_tier_search("   ") == []

    def test_profession_filter(self, kb: KnowledgeBase):
        hits = kb.three_tier_search("抗震等级", profession="结构", limit=10)
        assert hits, "结构专业库里应有「抗震等级」这条笔记"
        assert all(h.profession == "结构" for h in hits)

    def test_profession_filter_excludes_other_professions(self, kb: KnowledgeBase):
        # 消防专业库里没有「抗震等级」，闸门应把它过滤掉
        assert kb.three_tier_search("抗震等级", profession="消防") == []

    def test_limit_respected(self, kb: KnowledgeBase):
        assert len(kb.three_tier_search("防火分区", limit=1)) == 1


# ---------------------------------------------------------------------------
# 只读性与渲染
# ---------------------------------------------------------------------------


class TestReadOnly:
    def test_write_is_rejected(self, zc_db: Path):
        with KnowledgeBase(zc_db) as kb, pytest.raises(sqlite3.OperationalError):
            kb._con.execute("DELETE FROM docs")

    def test_update_is_rejected(self, zc_db: Path):
        with KnowledgeBase(zc_db) as kb, pytest.raises(sqlite3.OperationalError):
            kb._con.execute("UPDATE docs SET title='x'")

    def test_missing_file_raises(self, workdir: Path):
        with pytest.raises(FileNotFoundError):
            KnowledgeBase(workdir / "nope.sqlite3")


class TestRender:
    def test_render_basic(self):
        c = Citation(
            kind="条文", code="GB 50016-2014", title="建筑设计防火规范", clause="5.3.1", page_no=12
        )
        assert c.render(1) == "[1] GB 50016-2014《建筑设计防火规范》第 5.3.1 条，第 12 页"

    def test_render_with_locator(self):
        c = Citation(kind="条文", title="规范", clause="5.3.1", page_no=12, locator="表 5.3.1")
        rendered = c.render(2)
        assert rendered.startswith("[2]")
        assert "表 5.3.1" in rendered

    def test_render_deprecated_notes(self):
        c = Citation(
            kind="标准台账",
            code="GB 50016-2006",
            title="旧规范",
            status=DEPRECATED,
            replaced_by="GB 50016-2014",
        )
        rendered = c.render(1)
        assert "已废止" in rendered
        assert "已被 GB 50016-2014 替代" in rendered

    def test_render_fallback_to_path(self):
        c = Citation(kind="条文", source_path="02_工程项目库/某项目/笔记.md")
        assert "笔记.md" in c.render(1)

    def test_render_citations_list(self):
        items = [
            Citation(kind="条文", title="A", page_no=1),
            Citation(kind="条文", title="B", page_no=2),
        ]
        text = render_citations(items)
        assert text.count("[") == 2
        assert "A" in text and "B" in text

    def test_render_citations_empty(self):
        assert "无命中" in render_citations([])

    def test_as_dict_is_json_friendly(self):
        d = Citation(kind="条文", title="A", page_no=3, score=0.123456).as_dict()
        assert d["page_no"] == 3
        assert d["score"] == pytest.approx(0.1235)
