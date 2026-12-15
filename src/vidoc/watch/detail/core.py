"""取帧的规则：把"取什么"的写法换成原视频上的时刻，只做文字和数学。

四种写法，前两种就是图上格子标的编号，看到哪一格照抄就能取到它：
  0:05         主线格：这一秒的最后一帧
  0:05-2       补充格：这一秒的第 2 个断点
  0:17.5       精确时间：那一刻屏幕上显示的帧
  0:14..0:16   一段时间 [起, 止)：里面的连续帧拼成一张，两端都按时间算

另有 --crop 只取画面的一块：按转正后画面的比例写，agent 在缩略图上看到的位置照比例写就行；
--sheet 把这次的单帧拼成一张，比较散在各处的几个时刻时一次看完。
"""

import math
import re
from collections.abc import Mapping
from dataclasses import dataclass

from vidoc.timeline.ids import break_id, second_id, timestamp

# 一张图最多放几格：放 30 格时每格还看得清。一段时间超过就均匀取，想看得更密就把时间段缩短；
# --sheet 的单帧超过就报错，分几次取
MAX_CELLS = 30

# 四种写法：例子、名字、取什么。报错里的提示和命令帮助都从这里生成
WAYS = (
    ("0:05", "主线格", "这一秒的最后一帧，就是主线图上那一格"),
    ("0:05-2", "补充格", "这一秒的第 2 个断点，就是补充图上那一格"),
    ("0:17.5", "精确时间", "那一刻屏幕上显示的帧"),
    (
        "0:14..0:16",
        "一段时间",
        f"里面的连续帧拼成一张，超过 {MAX_CELLS} 帧就均匀取 {MAX_CELLS} 帧",
    ),
)
FORMS = "写法：" + "、".join(f"{example}（{name}）" for example, name, _ in WAYS)

CROP_EXAMPLE = "0.2,0.37,0.91,0.85"
CROP_HELP = (
    f"只取画面的一块：左,上,右,下，按转正后画面的比例写，0 到 1，如 {CROP_EXAMPLE}；"
    "在缩略图上看到的位置照比例写就行。单帧按原尺寸裁出，一段时间裁好再拼"
)
SHEET_HELP = (
    "把这次的单帧（主线格、补充格、精确时间）按写的顺序拼成一张，每格标写法和精确时间，"
    f"最多 {MAX_CELLS} 格；一段时间照旧各成一张。比较散在各处的几个时刻时用，一次看完"
)

_DIGITS = re.compile(r"[0-9]+")
_FRACTION = re.compile(r"[0-9]{1,3}")
_RATIO = re.compile(r"[0-9]*\.?[0-9]+")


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
class Crop:
    """画面的一块：转正后画面上的比例，0 ≤ 左 < 右 ≤ 1，0 ≤ 上 < 下 ≤ 1。"""

    left: float
    top: float
    right: float
    bottom: float


@dataclass(frozen=True)
class Box:
    """像素框：转正后原尺寸画面上的坐标，左上含、右下不含。"""

    left: int
    top: int
    right: int
    bottom: int

    @property
    def size(self) -> tuple[int, int]:
        return self.right - self.left, self.bottom - self.top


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


def name(spec: Spec) -> str:
    """写回成文字：编号照原样，时间写到百分之一秒。拼成一张时每格标的就是它。"""
    match spec:
        case Cell(second, n):
            return break_id(second, n) if n else second_id(second)
        case Instant(ms):
            return timestamp(ms)
        case Span(start, end):
            return f"{timestamp(start)}..{timestamp(end)}"


def check_sheet(specs: list[Spec]) -> None:
    """--sheet 拼的是单帧：一段时间本来就各成一张，不算在内。"""
    singles = sum(1 for spec in specs if not isinstance(spec, Span))
    if not singles:
        raise SpecError("--sheet 拼的是单帧（主线格、补充格、精确时间），这次没有单帧")
    if singles > MAX_CELLS:
        raise SpecError(f"--sheet 一张最多 {MAX_CELLS} 格，这次有 {singles} 个单帧，分几次取")


def parse_crop(text: str) -> Crop:
    parts = [part.strip() for part in text.split(",")]
    if len(parts) != 4 or not all(_RATIO.fullmatch(part) for part in parts):
        raise SpecError(f"--crop {text}：写成 左,上,右,下 四个 0 到 1 的比例，如 {CROP_EXAMPLE}")
    left, top, right, bottom = (float(part) for part in parts)
    if max(left, top, right, bottom) > 1:
        raise SpecError(f"--crop {text}：写成 左,上,右,下 四个 0 到 1 的比例，如 {CROP_EXAMPLE}")
    if left >= right or top >= bottom:
        raise SpecError(f"--crop {text}：左要小于右、上要小于下")
    return Crop(left, top, right, bottom)


def pixels(crop: Crop, width: int, height: int) -> Box:
    """比例换成 width × height 画面上的像素：向外取整，要看的东西不会被切掉一条边。"""
    left, right = _outward(crop.left, crop.right, width)
    top, bottom = _outward(crop.top, crop.bottom, height)
    return Box(left, top, right, bottom)


def resolve(spec: Spec, kept: Mapping[int, Kept], duration_ms: int) -> Instant | Span:
    """换成原视频上的时刻，并核对都在视频里。格子换成那一格那一帧的时间，取那一刻显示的就是它。"""
    match spec:
        case Cell(second, n):
            if second not in kept:
                last = second_id(max(kept))
                raise SpecError(f"{name(spec)}：视频里没有这一秒，只有 0:00 到 {last}")
            breaks = kept[second].break_ms
            if n == 0:
                return Instant(kept[second].main_ms)
            if not breaks:
                raise SpecError(f"{name(spec)}：这一秒没有断点，补充格只在画面变过的秒才有")
            if n > len(breaks):
                have = break_id(second, 1)
                if len(breaks) > 1:
                    have += f" 到 {break_id(second, len(breaks))}"
                raise SpecError(f"{name(spec)}：这一秒只有 {len(breaks)} 个断点（{have}）")
            return Instant(breaks[n - 1])
        case Instant(ms):
            if ms > duration_ms:
                raise SpecError(f"{timestamp(ms)}：超过视频时长 {timestamp(duration_ms)}")
            return spec
        case Span(_, end):
            if end > duration_ms:
                raise SpecError(f"{name(spec)}：超过视频时长 {timestamp(duration_ms)}")
            return spec


def sample(n: int, k: int) -> list[int]:
    """从 n 帧里均匀取 k 帧的下标：不超过 k 就全取，否则首尾都取、中间等距。"""
    if n <= k:
        return list(range(n))
    if k == 1:
        return [0]
    return [round(i * (n - 1) / (k - 1)) for i in range(k)]


def _outward(start: float, end: float, size: int) -> tuple[int, int]:
    # 先舍掉浮点误差（0.3 × 10 算出来是 3.0000000000000004），免得向外多取一个像素；
    # 比例再小也至少取一个像素
    a = math.floor(round(start * size, 6))
    b = math.ceil(round(end * size, 6))
    return a, max(b, a + 1)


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
