"""Command line interface: stats / calendar / check."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .core import (
    BookStats,
    build_calendar,
    check_warnings,
    draft_days,
    load_config,
    scan_book,
)


def _load(book: str, daily_target: int | None, warn_days: float | None):
    book_dir = Path(book)
    cfg = load_config(book_dir)
    if daily_target is not None:
        cfg.daily_target = daily_target
    if warn_days is not None:
        cfg.warn_days = warn_days
    stats = BookStats(scan_book(book_dir, cfg))
    return cfg, stats


def cmd_stats(args: argparse.Namespace) -> int:
    cfg, stats = _load(args.book, args.daily_target, None)
    days_left = draft_days(stats.draft_words, cfg.daily_target)
    if args.json:
        print(json.dumps({
            "title": cfg.title,
            "chapters": len(stats.chapters),
            "published_chapters": len(stats.published),
            "draft_chapters": len(stats.drafts),
            "total_words": stats.total_words,
            "published_words": stats.published_words,
            "draft_words": stats.draft_words,
            "average_words": round(stats.average_words, 1),
            "longest": ({"title": stats.longest.title, "words": stats.longest.words}
                        if stats.longest else None),
            "shortest": ({"title": stats.shortest.title, "words": stats.shortest.words}
                         if stats.shortest else None),
            "daily_target": cfg.daily_target,
            "draft_days": round(days_left, 2),
            "chapter_list": [
                {"title": c.title, "words": c.words, "status": c.status,
                 "date": c.day.isoformat(), "file": c.path.name}
                for c in stats.chapters
            ],
        }, ensure_ascii=False, indent=2))
        return 0
    print(f"《{cfg.title}》")
    print(f"章节：共 {len(stats.chapters)} 章"
          f"（已发布 {len(stats.published)} 章 / 存稿 {len(stats.drafts)} 章）")
    print(f"总字数：{stats.total_words} 字"
          f"（已发布 {stats.published_words} 字 / 存稿 {stats.draft_words} 字）")
    if stats.chapters:
        print(f"平均章长：{stats.average_words:.0f} 字")
        print(f"最长章：{stats.longest.title}（{stats.longest.words} 字）")
        print(f"最短章：{stats.shortest.title}（{stats.shortest.words} 字）")
    print(f"存稿可撑：{days_left:.1f} 天（按日更 {cfg.daily_target} 字估算，"
          f"约 {int(days_left)} 个完整更新日）")
    if args.list:
        print("\n逐章明细：")
        for c in stats.chapters:
            mark = "已发布" if c.status == "published" else "存稿  "
            print(f"  [{mark}] {c.title}  {c.words} 字  {c.day.isoformat()}")
    return 0


def cmd_calendar(args: argparse.Namespace) -> int:
    cfg, stats = _load(args.book, None, None)
    entries = build_calendar(stats.chapters, days=args.days)
    print(f"《{cfg.title}》最近 {args.days} 天更新日历（按已发布章节计）")
    peak = max((e.words for e in entries), default=0)
    for entry in entries:
        bar = "█" * round(entry.words / peak * 20) if peak else ""
        note = f"{entry.chapters} 章" if entry.chapters else "未更新"
        print(f"  {entry.day.isoformat()}  {entry.words:>6} 字  {note:<5} {bar}")
    total = sum(e.words for e in entries)
    active = sum(1 for e in entries if e.words > 0)
    print(f"合计 {total} 字，更新 {active}/{args.days} 天，"
          f"日均 {total / args.days:.0f} 字")
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    cfg, stats = _load(args.book, args.daily_target, args.warn_days)
    days_left = draft_days(stats.draft_words, cfg.daily_target)
    print(f"《{cfg.title}》存稿 {stats.draft_words} 字 / {len(stats.drafts)} 章，"
          f"按日更 {cfg.daily_target} 字可撑 {days_left:.1f} 天"
          f"（警戒线 {cfg.warn_days:g} 天）")
    warnings = check_warnings(stats, cfg.daily_target, cfg.warn_days)
    if not warnings:
        print("✅ 状态良好，暂无断更风险。")
        return 0
    for warning in warnings:
        print(f"⚠️  {warning}")
    return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="novel-toolkit",
        description="网文作者小工具：章节字数统计、存稿管理、更新日历与断更提醒（纯本地，不联网）。",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_stats = sub.add_parser("stats", help="统计总字数、章长、存稿能撑几天")
    p_stats.add_argument("book", help="书的目录（一本书一个目录）")
    p_stats.add_argument("--daily-target", type=int, default=None,
                         help="日更目标字数（默认读配置文件，否则 3000）")
    p_stats.add_argument("--list", action="store_true", help="逐章列出明细")
    p_stats.add_argument("--json", action="store_true", help="以 JSON 输出")
    p_stats.set_defaults(func=cmd_stats)

    p_cal = sub.add_parser("calendar", help="生成最近 N 天的更新日历")
    p_cal.add_argument("book", help="书的目录")
    p_cal.add_argument("--days", type=int, default=14, help="往前看多少天（默认 14）")
    p_cal.set_defaults(func=cmd_calendar)

    p_check = sub.add_parser("check", help="检查断更风险（有警告时退出码为 1）")
    p_check.add_argument("book", help="书的目录")
    p_check.add_argument("--daily-target", type=int, default=None,
                         help="日更目标字数（默认读配置文件，否则 3000）")
    p_check.add_argument("--warn-days", type=float, default=None,
                         help="存稿低于多少天就警告（默认读配置文件，否则 3）")
    p_check.set_defaults(func=cmd_check)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (NotADirectoryError, ValueError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
