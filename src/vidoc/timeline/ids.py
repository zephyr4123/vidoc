"""一条时间轴的写法：分钟 → 秒 → 断点三层归属，图、文件、任务、笔记、声音全程用同一套编号。

格式化和解析都只在这里：产物里打印出的时间，原样写回命令就能取到那一刻；一段时间一律写成
`起..止`（含起点、不含终点）。
"""

import re
from dataclasses import dataclass

# 一段数字最多 9 位：够写任何时长，又挡住几千位的数（Python 转不了，会抛出写法错之外的错）
_DIGITS = re.compile(r"[0-9]{1,9}")
_FRACTION = re.compile(r"[0-9]{1,3}")
_EXAMPLES = "0:44..0:50、1:02.5..1:03"


def second_id(second: int) -> str:
    """秒的编号：`0:05` 指 [0:05, 0:06) 这一秒；满一小时写成 `h:mm:ss`。"""
    if second < 0:
        raise ValueError(f"秒数不能为负：{second}")
    hours, rest = divmod(second, 3600)
    minutes, seconds = divmod(rest, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{seconds:02d}"
    return f"{minutes}:{seconds:02d}"


def break_id(second: int, n: int) -> str:
    """断点的编号：所属秒的编号加从 1 起的序号，看到编号就知道归属哪一秒。"""
    if n < 1:
        raise ValueError(f"断点序号从 1 开始：{n}")
    return f"{second_id(second)}-{n}"


def timestamp(ms: int) -> str:
    """精确时间，和秒的编号同一种写法：`1:00.08` 是第 1:00 秒里的 0.08 秒处。

    落在 10 毫秒上写两位小数，否则写到毫秒（`0:00.133`）：帧的时间常常不在 10 毫秒上，
    截掉就成了上一帧。
    """
    if ms < 0:
        raise ValueError(f"时间不能为负：{ms}")
    second, rest = divmod(ms, 1000)
    if rest % 10:
        return f"{second_id(second)}.{rest:03d}"
    return f"{second_id(second)}.{rest // 10:02d}"


def parse_second(text: str) -> int | None:
    """秒的编号读回秒数：`M:SS` 或 `H:MM:SS`；写法不对返回 None。"""
    parts = text.split(":")
    if len(parts) not in (2, 3) or not all(_DIGITS.fullmatch(p) for p in parts):
        return None
    if any(len(p) != 2 or int(p) >= 60 for p in parts[1:]):
        return None
    seconds = 0
    for p in parts:
        seconds = seconds * 60 + int(p)
    return seconds


def parse_time(text: str) -> int | None:
    """时间读回毫秒：`M:SS` 是整秒，`M:SS.s` 带小数，最多精确到毫秒；写法不对返回 None。"""
    clock, dot, fraction = text.partition(".")
    second = parse_second(clock)
    if second is None:
        return None
    if not dot:
        return second * 1000
    if not _FRACTION.fullmatch(fraction):
        return None
    return second * 1000 + int(fraction.ljust(3, "0"))


@dataclass(frozen=True)
class Span:
    """一段时间 [start_ms, end_ms)：命令里写的、产物里打印的都是 `起..止`。"""

    start_ms: int
    end_ms: int


class SpanError(ValueError):
    """一段时间写得不对，或超出了视频：消息说明错在哪。"""


def parse_span(text: str) -> Span:
    """`起..止` 读成一段时间，两端都按时间写；写法不对、起点不早于终点都抛 SpanError。"""
    start, dots, end = text.partition("..")
    a, b = parse_time(start), parse_time(end)
    if not dots or a is None or b is None:
        raise SpanError(f"{text}：看不懂，一段时间写成 起..止，两端都写时间，如 {_EXAMPLES}")
    if a >= b:
        raise SpanError(f"{text}：起点要早于终点")
    return Span(a, b)


def span_text(span: Span) -> str:
    return f"{timestamp(span.start_ms)}..{timestamp(span.end_ms)}"


def check_within(span: Span, duration_ms: int) -> None:
    if span.end_ms > duration_ms:
        raise SpanError(f"{span_text(span)}：超过视频时长 {timestamp(duration_ms)}")
