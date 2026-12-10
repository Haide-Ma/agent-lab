"""工具层测试：全部离线，覆盖正常路径与安全边界。"""

from __future__ import annotations

import pytest

from agent.tools import calculate, get_current_time, read_project_file, text_stats


class TestCalculate:
    @pytest.mark.parametrize(
        ("expr", "expected"),
        [
            ("1+1", "1+1 = 2"),
            ("(12 + 8) * 3 / 2", "(12 + 8) * 3 / 2 = 30"),
            ("2 ** 10", "2 ** 10 = 1024"),
            ("7 // 2", "7 // 2 = 3"),
            ("10 % 3", "10 % 3 = 1"),
            ("-5 + 3", "-5 + 3 = -2"),
            ("3.5 * 2", "3.5 * 2 = 7"),
        ],
    )
    def test_arithmetic(self, expr: str, expected: str):
        assert calculate.invoke({"expression": expr}) == expected

    def test_division_by_zero_is_reported(self):
        assert "除数不能为零" in calculate.invoke({"expression": "1/0"})

    def test_rejects_code_injection(self):
        for evil in (
            "__import__('os').system('echo pwned')",
            "open('/etc/passwd').read()",
            "[1,2,3]",
            "'abc' * 3",
            "x + 1",
        ):
            out = calculate.invoke({"expression": evil})
            assert out.startswith("错误："), f"{evil!r} 应被拒绝，实际返回 {out!r}"

    def test_huge_exponent_is_blocked(self):
        assert "指数过大" in calculate.invoke({"expression": "9 ** 9999"})

    def test_empty_expression(self):
        assert "表达式为空" in calculate.invoke({"expression": "   "})

    def test_overlong_expression(self):
        assert "表达式过长" in calculate.invoke({"expression": "1+" * 200 + "1"})

    def test_syntax_error(self):
        assert "语法不正确" in calculate.invoke({"expression": "1 +* 2"})


class TestCurrentTime:
    def test_valid_timezone(self):
        out = get_current_time.invoke({"timezone": "Asia/Shanghai"})
        assert "CST" in out or "UTC" in out
        assert "错误" not in out

    def test_utc(self):
        out = get_current_time.invoke({"timezone": "UTC"})
        assert out.startswith("20")
        assert "错误" not in out

    def test_invalid_timezone_is_friendly(self):
        out = get_current_time.invoke({"timezone": "Mars/Olympus"})
        assert "无法识别的时区" in out

    def test_default_argument(self):
        assert "错误" not in get_current_time.invoke({})


class TestTextStats:
    def test_counts(self):
        out = text_stats.invoke({"text": "你好 世界\nhello world"})
        assert "字符数=17" in out
        assert "行数=2" in out
        assert "词数=4" in out

    def test_empty_text(self):
        out = text_stats.invoke({"text": ""})
        assert "字符数=0" in out
        assert "行数=0" in out


class TestReadProjectFile:
    def test_reads_existing_file(self):
        out = read_project_file.invoke({"relative_path": "pyproject.toml"})
        assert "agent-lab" in out

    def test_truncates_long_content(self):
        out = read_project_file.invoke({"relative_path": "pyproject.toml", "max_chars": 20})
        assert "已截断" in out

    @pytest.mark.parametrize(
        "path",
        [
            "../outside.txt",
            "..\\outside.txt",
            "src/../../../../Windows/win.ini",
            "C:/Windows/win.ini",
        ],
    )
    def test_rejects_path_traversal(self, path: str):
        out = read_project_file.invoke({"relative_path": path})
        assert out.startswith("错误："), f"{path!r} 应被拒绝，实际返回 {out!r}"

    def test_missing_file(self):
        assert "文件不存在" in read_project_file.invoke({"relative_path": "no_such_file.txt"})
