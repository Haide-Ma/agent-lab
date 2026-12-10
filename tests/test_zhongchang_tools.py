"""工具层与路径守卫测试。

重点验证「AI 只能发现、不能删除/覆盖」这条铁律在代码层面成立：
* 读取只能在数据根目录内；
* 写入只能在沙盒目录内；
* 知识库本身只读。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from agent.zhongchang import paths, tools
from agent.zhongchang.kb import KnowledgeBase, build_seed_db


@pytest.fixture
def env(workdir: Path, monkeypatch: pytest.MonkeyPatch):
    """造一个假的资料库根目录 + 只读知识库，并注入工具层。"""
    data = (workdir / "资料库").resolve()
    for sub in ("01_企业知识库", "99_临时沙盒", "04_AI预处理", "02_工程项目库"):
        (data / sub).mkdir(parents=True)
    (data / "01_企业知识库" / "防火规范摘录.txt").write_text(
        "5.3.1 防火分区最大允许建筑面积…", encoding="utf-8"
    )
    (data / "secret.txt").write_text("不该被读到", encoding="utf-8")

    monkeypatch.setattr(paths, "DATA_ROOT", data)

    db = workdir / "kb.sqlite3"
    build_seed_db(db, overwrite=True)
    kb = KnowledgeBase(db)
    tools.set_kb(kb)
    try:
        yield {"data": data, "kb": kb}
    finally:
        tools.set_kb(None)
        kb.close()


# ---------------------------------------------------------------------------
# 路径守卫
# ---------------------------------------------------------------------------


class TestResolveRead:
    def test_relative_path_inside_root(self, env):
        p = paths.resolve_read("01_企业知识库/防火规范摘录.txt")
        assert p.name == "防火规范摘录.txt"
        assert p.is_file()

    def test_absolute_path_inside_root(self, env):
        target = env["data"] / "01_企业知识库" / "防火规范摘录.txt"
        assert paths.resolve_read(str(target)) == target.resolve()

    @pytest.mark.parametrize(
        "raw", ["../secret.txt", "..\\secret.txt", "C:\\Windows\\win.ini", "/etc/passwd"]
    )
    def test_outside_root_rejected(self, env, raw: str):
        with pytest.raises(paths.PathGuardError, match="越界|不在数据根目录"):
            paths.resolve_read(raw)

    def test_missing_file_rejected(self, env):
        with pytest.raises(paths.PathGuardError, match="不存在"):
            paths.resolve_read("01_企业知识库/nope.txt")

    def test_directory_rejected(self, env):
        with pytest.raises(paths.PathGuardError, match="不是文件"):
            paths.resolve_read("01_企业知识库")

    def test_empty_rejected(self, env):
        with pytest.raises(paths.PathGuardError, match="为空"):
            paths.resolve_read("   ")


class TestResolveWrite:
    def test_sandbox_allowed(self, env):
        p = paths.resolve_write("99_临时沙盒/result.md")
        assert p.name == "result.md"

    def test_ai_preprocess_allowed(self, env):
        assert paths.resolve_write("04_AI预处理/x.txt").parent.name == "04_AI预处理"

    @pytest.mark.parametrize(
        "raw",
        ["01_企业知识库/x.md", "02_工程项目库/x.md", "secret.txt", "../outside.md"],
    )
    def test_forbidden_targets(self, env, raw: str):
        with pytest.raises(paths.PathGuardError, match="禁止写入|越界"):
            paths.resolve_write(raw)

    def test_requires_filename(self, env):
        with pytest.raises(paths.PathGuardError, match="文件名"):
            paths.resolve_write("99_临时沙盒")

    def test_relative_display(self, env):
        p = paths.resolve_read("01_企业知识库/防火规范摘录.txt")
        assert paths.relative_display(p) == "01_企业知识库/防火规范摘录.txt"


# ---------------------------------------------------------------------------
# 工具行为
# ---------------------------------------------------------------------------


class TestReadSourceFile:
    def test_reads_content(self, env):
        out = tools.read_source_file.invoke({"relative_path": "01_企业知识库/防火规范摘录.txt"})
        assert "防火分区" in out
        assert "01_企业知识库/防火规范摘录.txt" in out

    def test_truncates(self, env):
        out = tools.read_source_file.invoke(
            {"relative_path": "01_企业知识库/防火规范摘录.txt", "max_chars": 5}
        )
        assert "已截断" in out

    def test_traversal_blocked(self, env):
        out = tools.read_source_file.invoke({"relative_path": "../secret.txt"})
        assert out.startswith("错误：")

    def test_missing(self, env):
        assert "不存在" in tools.read_source_file.invoke({"relative_path": "nope.txt"})


class TestWriteToSandbox:
    def test_creates_file(self, env):
        out = tools.write_to_sandbox.invoke(
            {"relative_path": "99_临时沙盒/out.md", "content": "你好"}
        )
        assert "已新建" in out
        target = env["data"] / "99_临时沙盒" / "out.md"
        assert target.read_text(encoding="utf-8") == "你好"

    def test_reports_overwrite(self, env):
        tools.write_to_sandbox.invoke({"relative_path": "99_临时沙盒/out.md", "content": "a"})
        out = tools.write_to_sandbox.invoke({"relative_path": "99_临时沙盒/out.md", "content": "b"})
        assert "已覆盖" in out

    def test_nested_dirs_created(self, env):
        out = tools.write_to_sandbox.invoke(
            {"relative_path": "99_临时沙盒/a/b/c.md", "content": "x"}
        )
        assert "已新建" in out

    @pytest.mark.parametrize("raw", ["01_企业知识库/x.md", "secret.txt"])
    def test_knowledge_base_write_blocked(self, env, raw: str):
        before = (
            (env["data"] / raw).read_text(encoding="utf-8")
            if (env["data"] / raw).exists()
            else None
        )
        out = tools.write_to_sandbox.invoke({"relative_path": raw, "content": "被污染的内容"})
        assert out.startswith("错误：")
        after = (
            (env["data"] / raw).read_text(encoding="utf-8")
            if (env["data"] / raw).exists()
            else None
        )
        assert after == before, "禁止写入的目标不应被创建或修改"


class TestSearchTools:
    def test_search_standards_hits(self, env):
        out = tools.search_standards.invoke({"query": "防火", "limit": 5})
        assert "命中" in out
        assert "GB 50016-2014" in out

    def test_search_standards_no_hit_says_insufficient(self, env):
        out = tools.search_standards.invoke({"query": "GB 99999-2099"})
        assert "未检索到" in out
        assert "不要编造" in out

    def test_check_status_current(self, env):
        out = tools.check_standard_status.invoke({"code": "22G101-1"})
        assert "现行有效" in out
        assert "22G101-1" in out

    def test_check_status_deprecated_shows_replacement(self, env):
        out = tools.check_standard_status.invoke({"code": "16G101-1"})
        assert "已废止" in out
        assert "22G101-1" in out

    def test_check_status_unknown(self, env):
        out = tools.check_standard_status.invoke({"code": "GB 99999-2099"})
        assert "未收录" in out
        assert "需补充原文" in out

    def test_three_tier_empty_says_insufficient(self, env):
        out = tools.three_tier_search.invoke({"query": "防火分区怎么划分"})
        assert "资料不足" in out or "没有命中" in out

    def test_review_queue_empty(self, env):
        assert "没有待处理项" in tools.review_queue.invoke({})


class TestToolRegistry:
    def test_all_tools_have_descriptions(self):
        for t in tools.ALL_TOOLS:
            assert t.description and len(t.description) > 10

    def test_tool_names(self):
        assert {t.name for t in tools.ALL_TOOLS} == {
            "search_standards",
            "check_standard_status",
            "three_tier_search",
            "review_queue",
            "read_source_file",
            "write_to_sandbox",
        }

    def test_no_write_tool_touches_knowledge_base(self):
        """唯一可写的工具必须只落在沙盒目录。"""
        assert tools.write_to_sandbox.name == "write_to_sandbox"
        assert set(paths.WRITE_SUBDIRS) == {"99_临时沙盒", "04_AI预处理"}
