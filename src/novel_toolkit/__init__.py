"""novel-toolkit — 网文作者小工具（纯本地，纯标准库）。"""

from .core import (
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

__version__ = "0.1.0"
__all__ = [
    "BookConfig", "BookStats", "Chapter", "build_calendar", "check_warnings",
    "count_words", "draft_days", "load_config", "scan_book", "__version__",
]
