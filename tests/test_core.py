import os
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from novel_toolkit.core import (  # noqa: E402
    BookConfig,
    BookStats,
    Chapter,
    build_calendar,
    check_warnings,
    count_words,
    draft_days,
    load_config,
    scan_book,
)


def make_chapter(words, status="published", day=date(2026, 12, 14), title="章"):
    return Chapter(path=Path(f"{title}.md"), title=title, words=words,
                   status=status, day=day)


class CountWordsTest(unittest.TestCase):
    def test_chinese_and_punctuation_each_count_one(self):
        # 你 好 ， 世 界 。 = 6
        self.assertEqual(count_words("你好，世界。"), 6)

    def test_whitespace_never_counts(self):
        self.assertEqual(count_words("你 好\n\n世　界\t"), 4)

    def test_ascii_letters_and_digits_count_per_character(self):
        self.assertEqual(count_words("abc123"), 6)

    def test_first_h1_title_not_counted(self):
        self.assertEqual(count_words("# 第001章 山门\n\n正文三字。"), 5)

    def test_later_heading_counts_as_text(self):
        # 正文。 (3) + 小节标题 (4)，## 标记不算
        self.assertEqual(count_words("# 标题\n\n正文。\n\n## 小节标题\n"), 7)

    def test_front_matter_not_counted(self):
        text = "---\ntitle: 测试\ndate: 2026-12-01\n---\n正文。"
        self.assertEqual(count_words(text), 3)

    def test_markdown_syntax_stripped(self):
        # **加粗** -> 加粗 (2)；[链接](url) -> 链接 (2)；图片整段去掉
        text = "**加粗**[链接](https://example.com)![图](a.png)"
        self.assertEqual(count_words(text), 4)

    def test_empty_text(self):
        self.assertEqual(count_words(""), 0)
        self.assertEqual(count_words("\n\n  \n"), 0)


class ScanBookTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.book = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, rel, text):
        path = self.book / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def test_subdirectory_classification(self):
        self.write("published/第001章.md", "# 第一章\n\n正文。")
        self.write("drafts/第002章.md", "# 第二章\n\n存稿。")
        self.write("存稿/第003章.md", "# 第三章\n\n存稿。")
        chapters = scan_book(self.book)
        status = {c.path.name: c.status for c in chapters}
        self.assertEqual(status, {"第001章.md": "published",
                                  "第002章.md": "draft",
                                  "第003章.md": "draft"})

    def test_filename_prefix_classification(self):
        self.write("[已发布]第001章.md", "正文。")
        self.write("存稿-第002章.md", "正文。")
        self.write("第003章.md", "正文。")  # 无标记默认存稿
        status = {c.path.name: c.status for c in scan_book(self.book)}
        self.assertEqual(status["[已发布]第001章.md"], "published")
        self.assertEqual(status["存稿-第002章.md"], "draft")
        self.assertEqual(status["第003章.md"], "draft")

    def test_config_published_list_and_settings(self):
        self.write("novel-toolkit.toml",
                   'title = "测试书"\ndaily_target = 2000\nwarn_days = 5\n'
                   'published = ["第001章.md"]\n')
        self.write("第001章.md", "正文。")
        self.write("第002章.md", "正文。")
        cfg = load_config(self.book)
        self.assertEqual((cfg.title, cfg.daily_target, cfg.warn_days),
                         ("测试书", 2000, 5))
        status = {c.path.name: c.status for c in scan_book(self.book, cfg)}
        self.assertEqual(status, {"第001章.md": "published", "第002章.md": "draft"})

    def test_subdirectory_beats_config_list(self):
        self.write("novel-toolkit.toml", 'published = ["第001章.md"]\n')
        self.write("drafts/第001章.md", "正文。")
        self.assertEqual(scan_book(self.book)[0].status, "draft")

    def test_readme_and_non_chapter_files_skipped(self):
        self.write("README.md", "说明说明说明")
        self.write("封面.png", "not a chapter")
        self.write(".hidden/第001章.md", "正文。")
        self.write("第001章.txt", "正文。")
        chapters = scan_book(self.book)
        self.assertEqual([c.path.name for c in chapters], ["第001章.txt"])

    def test_front_matter_date_overrides_mtime(self):
        path = self.write("published/第001章.md",
                          "---\ndate: 2026-12-01\n---\n# 第一章\n\n正文。")
        old = datetime(2026, 1, 1).timestamp()
        os.utime(path, (old, old))
        self.assertEqual(scan_book(self.book)[0].day, date(2026, 12, 1))

    def test_mtime_used_without_front_matter(self):
        path = self.write("published/第001章.md", "正文。")
        ts = datetime(2026, 12, 10, 12, 0).timestamp()
        os.utime(path, (ts, ts))
        self.assertEqual(scan_book(self.book)[0].day, date(2026, 12, 10))

    def test_missing_directory_raises(self):
        with self.assertRaises(NotADirectoryError):
            scan_book(self.book / "不存在")


class StatsTest(unittest.TestCase):
    def test_totals_average_longest_shortest(self):
        stats = BookStats([
            make_chapter(3000, "published", title="一"),
            make_chapter(2000, "published", title="二"),
            make_chapter(1000, "draft", title="三"),
        ])
        self.assertEqual(stats.total_words, 6000)
        self.assertEqual(stats.published_words, 5000)
        self.assertEqual(stats.draft_words, 1000)
        self.assertEqual(stats.average_words, 2000)
        self.assertEqual(stats.longest.title, "一")
        self.assertEqual(stats.shortest.title, "三")

    def test_empty_book_stats(self):
        stats = BookStats([])
        self.assertEqual((stats.total_words, stats.average_words), (0, 0.0))
        self.assertIsNone(stats.longest)
        self.assertIsNone(stats.shortest)


class DraftDaysTest(unittest.TestCase):
    def test_exact_and_fractional(self):
        self.assertEqual(draft_days(9000, 3000), 3.0)
        self.assertAlmostEqual(draft_days(6500, 2000), 3.25)

    def test_zero_drafts(self):
        self.assertEqual(draft_days(0, 3000), 0.0)

    def test_invalid_target(self):
        with self.assertRaises(ValueError):
            draft_days(1000, 0)


class CalendarTest(unittest.TestCase):
    def test_aggregation_and_zero_days(self):
        end = date(2026, 12, 14)
        chapters = [
            make_chapter(3000, "published", end),
            make_chapter(2000, "published", end),                 # 同一天两章
            make_chapter(2500, "published", end - timedelta(days=2)),
            make_chapter(9999, "draft", end),                      # 存稿不计
            make_chapter(8888, "published", end - timedelta(days=30)),  # 窗口外
        ]
        entries = build_calendar(chapters, days=3, end=end)
        self.assertEqual([e.day for e in entries],
                         [date(2026, 12, 12), date(2026, 12, 13), date(2026, 12, 14)])
        self.assertEqual([(e.words, e.chapters) for e in entries],
                         [(2500, 1), (0, 0), (5000, 2)])

    def test_invalid_days(self):
        with self.assertRaises(ValueError):
            build_calendar([], days=0)


class CheckWarningsTest(unittest.TestCase):
    TODAY = date(2026, 12, 14)

    def stats(self, draft_words, last_published_offset=0):
        chapters = [make_chapter(3000, "published",
                                 self.TODAY - timedelta(days=last_published_offset))]
        if draft_words:
            chapters.append(make_chapter(draft_words, "draft"))
        return BookStats(chapters)

    def test_healthy_stock_no_warning(self):
        warnings = check_warnings(self.stats(12000), 3000, 3, today=self.TODAY)
        self.assertEqual(warnings, [])

    def test_exactly_at_threshold_no_warning(self):
        # 9000 / 3000 = 正好 3 天，等于警戒线不警告
        warnings = check_warnings(self.stats(9000), 3000, 3, today=self.TODAY)
        self.assertEqual(warnings, [])

    def test_below_threshold_warns(self):
        warnings = check_warnings(self.stats(8999), 3000, 3, today=self.TODAY)
        self.assertEqual(len(warnings), 1)
        self.assertIn("断更风险", warnings[0])

    def test_no_drafts_warns(self):
        warnings = check_warnings(self.stats(0), 3000, 3, today=self.TODAY)
        self.assertTrue(any("没有任何存稿" in w for w in warnings))

    def test_stale_publishing_warns(self):
        warnings = check_warnings(self.stats(12000, last_published_offset=3),
                                  3000, 3, today=self.TODAY)
        self.assertTrue(any("3 天没有发布" in w for w in warnings))

    def test_yesterday_is_fine(self):
        warnings = check_warnings(self.stats(12000, last_published_offset=1),
                                  3000, 3, today=self.TODAY)
        self.assertEqual(warnings, [])

    def test_nothing_published_warns(self):
        stats = BookStats([make_chapter(12000, "draft")])
        warnings = check_warnings(stats, 3000, 3, today=self.TODAY)
        self.assertTrue(any("还没有任何已发布" in w for w in warnings))


if __name__ == "__main__":
    unittest.main()
