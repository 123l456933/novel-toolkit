"""Core logic for novel-toolkit: scanning, word counting, calendar, warnings.

Pure standard library. No network access anywhere in this package.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

CHAPTER_SUFFIXES = {".md", ".markdown", ".txt"}
PUBLISHED_DIRS = {"published", "publish", "已发布", "发布"}
DRAFT_DIRS = {"drafts", "draft", "存稿", "草稿"}
PUBLISHED_PREFIXES = ("[已发布]", "【已发布】", "published-", "已发布-")
DRAFT_PREFIXES = ("[存稿]", "【存稿】", "draft-", "存稿-")
CONFIG_NAME = "novel-toolkit.toml"

DEFAULT_DAILY_TARGET = 3000
DEFAULT_WARN_DAYS = 3


# ---------------------------------------------------------------- word count

_FRONT_MATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n?", re.DOTALL)
_LINK_RE = re.compile(r"\[([^\]]*)\]\([^)]*\)")          # [text](url) -> text
_IMAGE_RE = re.compile(r"!\[[^\]]*\]\([^)]*\)")          # ![alt](url) -> ""
_LINE_MARKER_RE = re.compile(r"^\s{0,3}(?:#{1,6}\s+|>\s?|[-*+]\s+|\d+[.)]\s+)", re.MULTILINE)
_EMPHASIS_RE = re.compile(r"(\*\*|__|\*|_|~~|`+)")


def split_front_matter(text: str) -> tuple[dict[str, str], str]:
    """Return (front-matter key/value pairs, body). Only simple key: value lines."""
    match = _FRONT_MATTER_RE.match(text)
    if not match:
        return {}, text
    meta: dict[str, str] = {}
    for line in match.group(1).splitlines():
        if ":" in line:
            key, _, value = line.partition(":")
            meta[key.strip().lower()] = value.strip().strip("\"'")
    return meta, text[match.end():]


def count_words(text: str) -> int:
    """Count words the way Chinese web-novel authors usually eyeball them.

    Rule (documented in README, keep in sync):
    - YAML front matter is not counted.
    - The first level-1 heading line (chapter title) is not counted.
      Later headings count as normal text.
    - Markdown syntax is stripped: heading/quote/list markers, emphasis
      markers, link URLs (link text counts), images (dropped entirely).
    - Everything else visible counts 1 per character: each Chinese
      character, each punctuation mark (full-width or half-width), each
      letter and each digit counts as 1.
    - Whitespace (spaces, tabs, newlines, full-width spaces) never counts.
    """
    _, body = split_front_matter(text)
    lines = body.splitlines()
    for i, line in enumerate(lines):
        if line.strip() == "":
            continue
        if re.match(r"^\s{0,3}#\s+\S", line):
            del lines[i]
        break
    body = "\n".join(lines)
    body = _IMAGE_RE.sub("", body)
    body = _LINK_RE.sub(r"\1", body)
    body = _LINE_MARKER_RE.sub("", body)
    body = _EMPHASIS_RE.sub("", body)
    return sum(1 for ch in body if not ch.isspace())


# ------------------------------------------------------------------- config

@dataclass
class BookConfig:
    title: str = ""
    daily_target: int = DEFAULT_DAILY_TARGET
    warn_days: float = DEFAULT_WARN_DAYS
    published: tuple[str, ...] = ()


def load_config(book_dir: Path) -> BookConfig:
    """Read novel-toolkit.toml in the book directory, if present."""
    path = book_dir / CONFIG_NAME
    if not path.is_file():
        return BookConfig(title=book_dir.name)
    with path.open("rb") as fh:
        data = tomllib.load(fh)
    cfg = BookConfig(title=str(data.get("title", book_dir.name)))
    if "daily_target" in data:
        cfg.daily_target = int(data["daily_target"])
    if "warn_days" in data:
        cfg.warn_days = float(data["warn_days"])
    if "published" in data:
        cfg.published = tuple(str(name) for name in data["published"])
    return cfg


# ------------------------------------------------------------------ chapters

@dataclass
class Chapter:
    path: Path
    title: str
    words: int
    status: str  # "published" | "draft"
    day: date    # front-matter date if given, else file modification date


def _classify(path: Path, book_dir: Path, cfg: BookConfig) -> str:
    """Decide published vs draft.

    Precedence: sub-directory > filename prefix > config published
    list > default draft.
    """
    rel_parts = path.relative_to(book_dir).parts[:-1]
    for part in rel_parts:
        if part.lower() in PUBLISHED_DIRS:
            return "published"
        if part.lower() in DRAFT_DIRS:
            return "draft"
    name = path.name
    if name.startswith(PUBLISHED_PREFIXES):
        return "published"
    if name.startswith(DRAFT_PREFIXES):
        return "draft"
    if name in cfg.published:
        return "published"
    return "draft"


def _chapter_day(meta: dict[str, str], path: Path) -> date:
    for key in ("published", "published_date", "date"):
        raw = meta.get(key)
        if raw:
            try:
                return date.fromisoformat(raw[:10])
            except ValueError:
                pass
    return datetime.fromtimestamp(path.stat().st_mtime).date()


def _chapter_title(meta: dict[str, str], body: str, path: Path) -> str:
    if meta.get("title"):
        return meta["title"]
    for line in body.splitlines():
        match = re.match(r"^\s{0,3}#\s+(.+?)\s*$", line)
        if match:
            return match.group(1)
        if line.strip():
            break
    return path.stem


def scan_book(book_dir: str | Path, cfg: BookConfig | None = None) -> list[Chapter]:
    """Scan a book directory recursively for .md/.txt chapter files.

    Hidden files/directories and README files are skipped.
    Chapters are returned sorted by file name, so chapter order
    holds even when published/ and drafts/ are separate folders.
    """
    book_dir = Path(book_dir)
    if not book_dir.is_dir():
        raise NotADirectoryError(f"不是一个目录: {book_dir}")
    if cfg is None:
        cfg = load_config(book_dir)
    chapters: list[Chapter] = []
    for path in sorted(book_dir.rglob("*"), key=lambda p: (p.name, str(p))):
        if not path.is_file() or path.suffix.lower() not in CHAPTER_SUFFIXES:
            continue
        rel = path.relative_to(book_dir)
        if any(part.startswith(".") for part in rel.parts):
            continue
        if path.stem.lower() == "readme":
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        meta, body = split_front_matter(text)
        chapters.append(Chapter(
            path=path,
            title=_chapter_title(meta, body, path),
            words=count_words(text),
            status=_classify(path, book_dir, cfg),
            day=_chapter_day(meta, path),
        ))
    return chapters


# --------------------------------------------------------------------- stats

@dataclass
class BookStats:
    chapters: list[Chapter] = field(default_factory=list)

    @property
    def published(self) -> list[Chapter]:
        return [c for c in self.chapters if c.status == "published"]

    @property
    def drafts(self) -> list[Chapter]:
        return [c for c in self.chapters if c.status == "draft"]

    @property
    def total_words(self) -> int:
        return sum(c.words for c in self.chapters)

    @property
    def published_words(self) -> int:
        return sum(c.words for c in self.published)

    @property
    def draft_words(self) -> int:
        return sum(c.words for c in self.drafts)

    @property
    def average_words(self) -> float:
        if not self.chapters:
            return 0.0
        return self.total_words / len(self.chapters)

    @property
    def longest(self) -> Chapter | None:
        return max(self.chapters, key=lambda c: c.words, default=None)

    @property
    def shortest(self) -> Chapter | None:
        return min(self.chapters, key=lambda c: c.words, default=None)


def draft_days(draft_words: int, daily_target: int) -> float:
    """How many days the draft stock lasts at the daily target."""
    if daily_target <= 0:
        raise ValueError("daily_target 必须大于 0")
    return draft_words / daily_target


# ------------------------------------------------------------------ calendar

@dataclass
class DayEntry:
    day: date
    words: int = 0
    chapters: int = 0


def build_calendar(chapters: list[Chapter], days: int = 14,
                   end: date | None = None) -> list[DayEntry]:
    """Published words per day for the last `days` days ending at `end`.

    A chapter's day comes from its front matter (date / published)
    when present, otherwise from the file modification time. Drafts
    are not counted: the calendar shows what actually went out.
    """
    if days <= 0:
        raise ValueError("days 必须大于 0")
    end = end or date.today()
    start = end - timedelta(days=days - 1)
    entries = {start + timedelta(days=i): DayEntry(start + timedelta(days=i))
               for i in range(days)}
    for chapter in chapters:
        if chapter.status != "published":
            continue
        entry = entries.get(chapter.day)
        if entry is not None:
            entry.words += chapter.words
            entry.chapters += 1
    return [entries[d] for d in sorted(entries)]


# -------------------------------------------------------------------- check

def check_warnings(stats: BookStats, daily_target: int = DEFAULT_DAILY_TARGET,
                   warn_days: float = DEFAULT_WARN_DAYS,
                   today: date | None = None) -> list[str]:
    """Return human-readable hiatus-risk warnings (empty = all good)."""
    today = today or date.today()
    warnings: list[str] = []
    days_left = draft_days(stats.draft_words, daily_target)
    if stats.draft_words == 0:
        warnings.append("没有任何存稿：今天不写，明天就断更。")
    elif days_left < warn_days:
        warnings.append(
            f"存稿只够 {days_left:.1f} 天（{stats.draft_words} 字 ÷ 日更目标 "
            f"{daily_target} 字），低于 {warn_days:g} 天警戒线，有断更风险。"
        )
    if stats.published:
        last_day = max(c.day for c in stats.published)
        gap = (today - last_day).days
        if gap >= 2:
            warnings.append(f"已 {gap} 天没有发布新章（最近一次发布：{last_day.isoformat()}）。")
    else:
        warnings.append("还没有任何已发布章节。")
    return warnings
