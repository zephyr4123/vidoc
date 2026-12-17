"""整理引擎给的句子：去掉空句，时间加回全片、裁进听的那一段，按开始时间排好。

引擎给的时间从它听的那一段的开头算，可能超出这一段（结束早于开始、跨过段尾），这里统一收进
[段首, 段尾]。哪些输出不算人声是各引擎自己的习惯（如 whisper 的 [BLANK_AUDIO]），在引擎里处理。
"""

from collections.abc import Iterable
from dataclasses import dataclass

from vidoc.timeline.ids import Span


@dataclass(frozen=True)
class Line:
    start_ms: int
    end_ms: int
    text: str


def key(engine: str, language: str | None, span: Span | None) -> str:
    """一次转写的名字：引擎、按什么语言听（没给不写）、只听一段时那一段的起止毫秒。同样的请求同一个
    名字，0:14..0:16 和 0:14.0..0:16.00 也是同一个。"""
    parts = [engine, *([language] if language else [])]
    if span is not None:
        parts.append(f"r{span.start_ms:08d}-{span.end_ms:08d}")
    return "-".join(parts)


def tidy(lines: Iterable[Line], start_ms: int, end_ms: int) -> list[Line]:
    """start_ms、end_ms：听的那一段在全片的起止；整片就是 0 和片长。"""
    kept = []
    for line in lines:
        text = line.text.strip()
        start = max(start_ms + line.start_ms, start_ms)
        if not text or start >= end_ms:
            continue
        end = min(max(start_ms + line.end_ms, start), end_ms)
        kept.append(Line(start, end, text))
    return sorted(kept, key=lambda line: (line.start_ms, line.end_ms))
