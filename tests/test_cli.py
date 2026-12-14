import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from novel_toolkit.cli import main  # noqa: E402


class CliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.book = Path(self.tmp.name)
        (self.book / "published").mkdir()
        (self.book / "drafts").mkdir()
        (self.book / "published" / "第001章.md").write_text(
            "# 第一章\n\n" + "正" * 100, encoding="utf-8")
        (self.book / "drafts" / "第002章.md").write_text(
            "# 第二章\n\n" + "稿" * 50, encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_stats_text(self):
        code, out, _ = self.run_cli(["stats", str(self.book), "--list"])
        self.assertEqual(code, 0)
        self.assertIn("总字数：150 字", out)
        self.assertIn("存稿可撑", out)

    def test_stats_json(self):
        code, out, _ = self.run_cli(["stats", str(self.book), "--json"])
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(data["total_words"], 150)
        self.assertEqual(data["draft_words"], 50)
        self.assertEqual(len(data["chapter_list"]), 2)

    def test_calendar(self):
        code, out, _ = self.run_cli(["calendar", str(self.book), "--days", "7"])
        self.assertEqual(code, 0)
        self.assertIn("更新日历", out)
        self.assertIn("合计 100 字", out)

    def test_check_warns_and_returns_1_when_stock_low(self):
        # 存稿 50 字，日更目标 3000 -> 远低于警戒线
        code, out, _ = self.run_cli(["check", str(self.book)])
        self.assertEqual(code, 1)
        self.assertIn("断更风险", out)

    def test_check_ok_returns_0(self):
        code, out, _ = self.run_cli(
            ["check", str(self.book), "--daily-target", "10", "--warn-days", "3"])
        self.assertEqual(code, 0)
        self.assertIn("状态良好", out)

    def test_missing_book_returns_2(self):
        code, _, err = self.run_cli(["stats", str(self.book / "没有这本书")])
        self.assertEqual(code, 2)
        self.assertIn("错误", err)


if __name__ == "__main__":
    unittest.main()
