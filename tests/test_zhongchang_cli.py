"""命令行测试：编号抽取、离线 demo、自检。

只验证不依赖大模型的部分（--check / --demo），真实问答需要 API Key。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from agent.zhongchang import tools
from agent.zhongchang.cli import DEMO_QUESTIONS, extract_codes, main, run_check, run_demo
from agent.zhongchang.kb import KnowledgeBase, build_seed_db


@pytest.fixture
def zc_kb(workdir: Path):
    db = workdir / "kb.sqlite3"
    build_seed_db(db, overwrite=True)
    kb = KnowledgeBase(db)
    tools.set_kb(kb)
    try:
        yield kb
    finally:
        tools.set_kb(None)
        kb.close()


class TestExtractCodes:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("GB 50016 里防火分区怎么划分？", ["GB50016"]),
            ("GB50016-2014 第 5.3.1 条", ["GB50016-2014"]),
            ("16G101-1 还能用吗", ["16G101-1"]),
            ("22G101-1", ["22G101-1"]),
            ("GB/T 50353-2013 怎么算面积", ["GB/T50353-2013"]),
            ("没有编号的问题", []),
            ("", []),
        ],
    )
    def test_extract(self, text: str, expected: list[str]):
        assert extract_codes(text) == expected

    def test_deduplicates(self):
        assert extract_codes("GB 50016 和 GB50016 是同一个") == ["GB50016"]


class TestDemo:
    def test_demo_reports_all_four_steps(self, zc_kb):
        out = run_demo("GB 50016 里防火分区怎么划分？")
        for marker in ("【问题】", "【第 1 步：版本核验】", "【第 2 步", "【第 3 步", "【第 4 步"):
            assert marker in out

    def test_demo_detects_code_and_resolves_version(self, zc_kb):
        out = run_demo("GB 50016 里防火分区怎么划分？")
        assert "GB50016" in out
        assert "存在多版本" in out

    def test_demo_redirects_deprecated_to_replacement(self, zc_kb):
        out = run_demo("16G101-1 还能用吗？")
        assert "已废止" in out
        assert "22G101-1" in out

    def test_demo_without_code_uses_ranking(self, zc_kb):
        out = run_demo("汽车库的防火分区最大允许面积是多少？")
        assert "GB 50067-2014" in out

    def test_demo_empty_library_says_insufficient(self, zc_kb):
        out = run_demo("某个库里根本不存在的资料")
        assert "资料不足" in out or "无可用引用" in out

    def test_all_demo_questions_run(self, zc_kb):
        for q in DEMO_QUESTIONS:
            assert run_demo(q)


class TestCheck:
    def test_check_passes(self, zc_kb):
        assert run_check() == 0

    def test_check_mentions_tools(self, zc_kb, capsys):
        run_check()
        out = capsys.readouterr().out
        assert "search_standards" in out
        assert "standards : 46" in out or "标准 standards : 46" in out


class TestMainEntry:
    def test_no_args_is_error(self, zc_kb, capsys):
        with pytest.raises(SystemExit) as exc:
            main([])
        assert exc.value.code == 2

    def test_check_flag(self, zc_kb):
        assert main(["--check"]) == 0

    def test_demo_flag(self, zc_kb, capsys):
        assert main(["--demo", "16G101-1 还能用吗？"]) == 0
        assert "22G101-1" in capsys.readouterr().out
