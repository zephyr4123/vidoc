"""声音图表的纯逻辑：一张图、一张表覆盖哪段时间，行距和刻度怎么取，每行的分贝，人声挂在哪一行。

输入是每 10 毫秒一格的均方功率（线性，满幅正弦约 0.5），由 impl/bands.py 从音轨算出；
这里只做加减、取对数和排版。时间写法全部来自 timeline，和画面同一条时间轴。
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from unicodedata import east_asian_width

from vidoc.timeline.ids import parse_span, second_id, timestamp

HOP_MS = 10
FLOOR_DB = -90.0
# 条形从 -60 dB 起算，每 3 dB 一格，0 dB 是 20 格
BAR_FROM_DB = -60.0
BAR_DB = 3.0
# 行距和刻度都从这组好读的步长里挑（毫秒）
STEPS = (10, 20, 50, 100, 200, 500, 1_000, 2_000, 5_000, 10_000, 30_000, 60_000, 300_000)
TABLE_ROWS = 60
MAJOR_TICKS = 12
MINUTE_MS = 60_000
COLUMNS = ("均", "峰", "低", "中", "高")


@dataclass(frozen=True)
class Window:
    """一张图、一张表覆盖的时间 [start_ms, end_ms)。"""

    start_ms: int
    end_ms: int


@dataclass(frozen=True)
class Levels:
    """从 start_ms 起每 10 毫秒一格的均方功率：全频和低、中、高三个频段。"""

    start_ms: int
    full: Sequence[float]
    low: Sequence[float]
    mid: Sequence[float]
    high: Sequence[float]


@dataclass(frozen=True)
class Row:
    start_ms: int
    mean_db: float
    peak_db: float
    low_db: float
    mid_db: float
    high_db: float


@dataclass(frozen=True)
class Sentence:
    # 全片按出现顺序从 1 编号，图上的横条和表里用同一个号
    n: int
    start_ms: int
    end_ms: int
    text: str


@dataclass(frozen=True)
class Heard:
    """转写过：用的引擎、识别出的语言、全片的句子（可能为空）。没转写过就不给这个。"""

    engine: str
    language: str | None
    sentences: list[Sentence]


@dataclass(frozen=True)
class Ticks:
    # 每一格一条细线；major 上写时间
    minor: list[int]
    major: list[int]


class SpanError(ValueError):
    """时间段写得不对，或超出了视频：一个都不生成，说明错在哪。"""


def parse_spans(texts: Sequence[str]) -> list[Window]:
    """命令里写的时间段，和 vidoc frame 的一段时间同一种写法：`0:44..0:50`、`1:02.5..1:03`。"""
    windows = []
    for text in texts:
        if ".." not in text:
            raise SpanError(f"{text}：一段时间写成 起..止，如 0:44..0:50")
        span = parse_span(text)
        if span is None:
            raise SpanError(f"{text}：看不懂，两端都写时间，如 0:44..0:50、1:02.5..1:03")
        if span[0] >= span[1]:
            raise SpanError(f"{text}：起点要早于终点")
        windows.append(Window(*span))
    return windows


def check_within(windows: Sequence[Window], duration_ms: int) -> None:
    for w in windows:
        if w.end_ms > duration_ms:
            span = f"{timestamp(w.start_ms)}..{timestamp(w.end_ms)}"
            raise SpanError(f"{span}：超过视频时长 {timestamp(duration_ms)}")


def titles(window: Window, minute: int | None) -> tuple[str, str]:
    """表和图的标题：一分钟的写第几分钟和覆盖哪几秒，放大的一段写起止。图上只用英文和数字。"""
    if minute is None:
        a, b = timestamp(window.start_ms), timestamp(window.end_ms)
        return f"{a}–{b} 的声音", f"{a}-{b}"
    first = second_id(window.start_ms // 1_000)
    last = second_id((window.end_ms - 1) // 1_000)
    return f"第 {minute} 分钟的声音（{first}–{last}）", f"minute {minute}  {first}-{last}"


def minutes(duration_ms: int) -> list[Window]:
    """每分钟一张图和一张表，和主线图 m0000 同一个分钟编号；最后一分钟截到片尾。"""
    return [
        Window(start, min(start + MINUTE_MS, duration_ms))
        for start in range(0, duration_ms, MINUTE_MS)
    ]


def step(span_ms: int, most: int) -> int:
    """不超过 most 格的最小步长：一分钟的表每行 1 秒，放大的一段按长短取。"""
    for s in STEPS:
        if math.ceil(span_ms / s) <= most:
            return s
    return STEPS[-1]


def label(ms: int, step_ms: int) -> str:
    """整秒的步长写成秒的编号（`0:05`），其余写精确时间（`0:05.50`）：同一张表里写法一致。"""
    if step_ms % 1_000 == 0 and ms % 1_000 == 0:
        return second_id(ms // 1_000)
    return timestamp(ms)


def ticks(window: Window) -> Ticks:
    """图的刻度：细线和表的行距一致（一分钟就是每秒一条，对上主线图的一格一秒），约 12 个标签。"""
    span = window.end_ms - window.start_ms
    return Ticks(_grid(window, step(span, TABLE_ROWS)), _grid(window, step(span, MAJOR_TICKS)))


def rows(levels: Levels, window: Window, step_ms: int) -> list[Row]:
    """按 step_ms 一行汇总：均值是这一行的平均功率，峰值是其中最响的 10 毫秒。"""
    out = []
    for start in range(window.start_ms, window.end_ms, step_ms):
        a, b = _cells(levels, start, min(start + step_ms, window.end_ms))
        full = levels.full[a:b]
        out.append(
            Row(
                start,
                _db(_mean(full)),
                _db(max(full, default=0.0)),
                _db(_mean(levels.low[a:b])),
                _db(_mean(levels.mid[a:b])),
                _db(_mean(levels.high[a:b])),
            )
        )
    return out


def loudest(levels: Levels, window: Window) -> tuple[int, float]:
    """窗口里最响的 10 毫秒：开始的时刻和分贝；一样响取最早的。"""
    a, b = _cells(levels, window.start_ms, window.end_ms)
    best = max(range(a, b), key=lambda i: (levels.full[i], -i))
    return levels.start_ms + best * HOP_MS, _db(levels.full[best])


def number(lines: Sequence[tuple[int, int, str]]) -> list[Sentence]:
    """转写出的句子（已按时间排好）全片编号。"""
    return [Sentence(i, start, end, text) for i, (start, end, text) in enumerate(lines, 1)]


def overlapping(sentences: Sequence[Sentence], window: Window) -> list[Sentence]:
    return [s for s in sentences if s.start_ms < window.end_ms and s.end_ms > window.start_ms]


def table(
    title: str,
    chart: str,
    window: Window,
    lines: Sequence[Row],
    step_ms: int,
    peak: tuple[int, float],
    heard: Heard | None,
) -> str:
    """逐行表（Markdown）：和同名的图是同一份数据。只写这个视频的数，读法在 skill 的 audio.md。"""
    said = overlapping(heard.sentences, window) if heard else []
    info = (
        f"图：`{chart}`。每行 {step_ms / 1000:g} 秒。"
        f"最响：{timestamp(peak[0])}，{_int(peak[1])} dB。{_speech(heard, len(said))}"
    )
    width = max(len(label(r.start_ms, step_ms)) for r in lines)
    body = [_pad("时间", width) + "".join(f"{'':3}{c}" for c in COLUMNS)]
    under: dict[int, list[Sentence]] = {}
    for s in said:
        at = max(s.start_ms, window.start_ms)
        under.setdefault(at - (at - window.start_ms) % step_ms, []).append(s)
    for r in lines:
        values = (r.mean_db, r.peak_db, r.low_db, r.mid_db, r.high_db)
        bar = "█" * max(0, round((r.mean_db - BAR_FROM_DB) / BAR_DB))
        cells = "".join(f"{_int(v):>5}" for v in values)
        body.append(f"{label(r.start_ms, step_ms):<{width}}{cells}  {bar}".rstrip())
        for s in under.get(r.start_ms, []):
            body.append(f"{'':{width + 2}}[{s.n}] {_span(s)} {s.text}")
    return f"# {title}\n\n{info}\n\n```text\n" + "\n".join(body) + "\n```\n"


def _speech(heard: Heard | None, here: int) -> str:
    if heard is None:
        return "人声：未转写。"
    if not heard.sentences:
        return "人声：没有识别出。"
    return (
        f"人声 {here} 句（全片 {len(heard.sentences)} 句，{heard.engine}，语言 {heard.language}）。"
    )


def _span(s: Sentence) -> str:
    """句子的时间只写到秒：模型给的时间只有这么准。"""
    last = max(s.start_ms, s.end_ms - 1)
    return f"{second_id(s.start_ms // 1_000)}–{second_id(last // 1_000)}"


def _grid(window: Window, every: int) -> list[int]:
    first = -(-window.start_ms // every) * every
    return list(range(first, window.end_ms + 1, every))


def _cells(levels: Levels, start_ms: int, end_ms: int) -> tuple[int, int]:
    a = (start_ms - levels.start_ms) // HOP_MS
    b = -(-(end_ms - levels.start_ms) // HOP_MS)
    return max(a, 0), min(max(b, a + 1), len(levels.full))


def _mean(values: Sequence[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def _db(power: float) -> float:
    return max(FLOOR_DB, 10 * math.log10(power)) if power > 0 else FLOOR_DB


def _int(db: float) -> str:
    return str(round(db) + 0)


def _pad(text: str, width: int) -> str:
    """按终端里的显示宽度补空格：中文字占两格。"""
    shown = sum(2 if east_asian_width(c) in "WF" else 1 for c in text)
    return text + " " * max(0, width - shown)
