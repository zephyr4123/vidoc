"""取帧的规则：把"取什么"的写法换成原视频上的时刻，只做文字和数学。

四种写法，前两种就是图上格子标的编号，看到哪一格照抄就能取到它：
  0:05         主线格：这一秒的最后一帧
  0:05-2       补充格：这一秒的第 2 个断点
  0:17.5       精确时间：那一刻屏幕上显示的帧
  0:14..0:16   一段时间 [起, 止)：里面的连续帧拼成一张，两端都按时间算
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass

from vidoc.timeline.ids import break_id, second_id, timestamp

# 一段时间最多放几帧：一张图放 30 格时每格还看得清；想看得更密就把时间段缩短
MAX_SPAN_FRAMES = 30

# 四种写法：例子、名字、取什么。报错里的提示和命令帮助都从这里生成
WAYS = (
    ("0:05", "主线格", "这一秒的最后一帧，就是主线图上那一格"),
    ("0:05-2", "补充格", "这一秒的第 2 个断点，就是补充图上那一格"),
    ("0:17.5", "精确时间", "那一刻屏幕上显示的帧"),
    (
        "0:14..0:16",
        "一段时间",
        f"里面的连续帧拼成一张，超过 {MAX_SPAN_FRAMES} 帧就均匀取 {MAX_SPAN_FRAMES} 帧",
    ),
)
FORMS = "写法：" + "、".join(f"{example}（{name}）" for example, name, _ in WAYS)

_DIGITS = re.compile(r"[0-9]+")
_FRACTION = re.compile(r"[0-9]{1,3}")


@dataclass(frozen=True)
class Cell:
    """格子编号：n = 0 是主线格，n ≥ 1 是这一秒的第 n 个断点。"""

    second: int
    n: int


@dataclass(frozen=True)
class Instant:
    ms: int


@dataclass(frozen=True)
class Span:
    start_ms: int
    end_ms: int


Spec = Cell | Instant | Span


@dataclass(frozen=True)
class Kept:
    """一秒里留下的帧的时间：断点按先后排，主线帧是这一秒的最后一帧。"""

    main_ms: int
    break_ms: tuple[int, ...]


class SpecError(ValueError):
    """写法不对，或指向视频里没有的画面；消息说明哪里不对、有什么可取。"""


def parse(text: str) -> Spec:
    if ".." in text:
        start, _, end = text.partition("..")
        a, b = _ms(start), _ms(end)
        if a is None or b is None:
            raise SpecError(f"{text}：看不懂，一段时间的两端都写时间。{FORMS}")
        if a >= b:
            raise SpecError(f"{text}：起点要早于终点")
        return Span(a, b)
    head, dash, n = text.partition("-")
    if dash:
        second = _second(head)
        if second is None or not _DIGITS.fullmatch(n) or int(n) < 1:
            raise SpecError(f"{text}：看不懂。{FORMS}")
        return Cell(second, int(n))
    if "." in text:
        ms = _ms(text)
        if ms is None:
            raise SpecError(f"{text}：看不懂。{FORMS}")
        return Instant(ms)
    second = _second(text)
    if second is None:
        raise SpecError(f"{text}：看不懂。{FORMS}")
    return Cell(second, 0)


def resolve(spec: Spec, kept: Mapping[int, Kept], duration_ms: int) -> Instant | Span:
    """换成原视频上的时刻，并核对都在视频里。格子换成那一格那一帧的时间，取那一刻显示的就是它。"""
    match spec:
        case Cell(second, n):
            name = break_id(second, n) if n else second_id(second)
            if second not in kept:
                last = second_id(max(kept))
                raise SpecError(f"{name}：视频里没有这一秒，只有 0:00 到 {last}")
            breaks = kept[second].break_ms
            if n == 0:
                return Instant(kept[second].main_ms)
            if not breaks:
                raise SpecError(f"{name}：这一秒没有断点，补充格只在画面变过的秒才有")
            if n > len(breaks):
                have = break_id(second, 1)
                if len(breaks) > 1:
                    have += f" 到 {break_id(second, len(breaks))}"
                raise SpecError(f"{name}：这一秒只有 {len(breaks)} 个断点（{have}）")
            return Instant(breaks[n - 1])
        case Instant(ms):
            if ms > duration_ms:
                raise SpecError(f"{timestamp(ms)}：超过视频时长 {timestamp(duration_ms)}")
            return spec
        case Span(start, end):
            if end > duration_ms:
                name = f"{timestamp(start)}..{timestamp(end)}"
                raise SpecError(f"{name}：超过视频时长 {timestamp(duration_ms)}")
            return spec


def sample(n: int, k: int) -> list[int]:
    """从 n 帧里均匀取 k 帧的下标：不超过 k 就全取，否则首尾都取、中间等距。"""
    if n <= k:
        return list(range(n))
    if k == 1:
        return [0]
    return [round(i * (n - 1) / (k - 1)) for i in range(k)]


def _second(text: str) -> int | None:
    """`M:SS` 或 `H:MM:SS` 换成秒数；写法不对返回 None。"""
    parts = text.split(":")
    if len(parts) not in (2, 3) or not all(_DIGITS.fullmatch(p) for p in parts):
        return None
    if any(len(p) != 2 or int(p) >= 60 for p in parts[1:]):
        return None
    seconds = 0
    for p in parts:
        seconds = seconds * 60 + int(p)
    return seconds


def _ms(text: str) -> int | None:
    """时间换成毫秒：`M:SS` 是整秒，`M:SS.s` 带小数，最多精确到毫秒；写法不对返回 None。"""
    clock, dot, fraction = text.partition(".")
    second = _second(clock)
    if second is None:
        return None
    if not dot:
        return second * 1000
    if not _FRACTION.fullmatch(fraction):
        return None
    return second * 1000 + int(fraction.ljust(3, "0"))
