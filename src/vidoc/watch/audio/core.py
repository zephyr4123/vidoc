"""声音图表的纯逻辑：一张图、一张表覆盖哪段时间，行距和刻度怎么取，每行的分贝和画面变化，转写挂在
哪一行，agent 写回的拍网格落在哪一行。

输入是每 10 毫秒一格的均方功率（线性，满幅正弦约 0.5），由 impl/bands.py 从音轨算出；取过帧的
还有逐帧的新增信息（split/frames 记下的）。这里只做加减、取对数和排版。时间写法全部来自 timeline，
和画面同一条时间轴。
"""

import math
import re
from bisect import bisect_left
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from enum import Enum
from fractions import Fraction

from vidoc.timeline.ids import Span, parse_time, second_id, span_text, timestamp

HOP_MS = 10
MINUTE_MS = 60_000
# 低、中、高三个频段的分界（Hz）
LOW_HZ, HIGH_HZ = 150, 2_000
# 数字静音记作 -90 dBFS
FLOOR_DB = -90.0
# 图的纵轴、表的条形都从 -60 dBFS 画起，每 3 dB 一格条形（0 dB 是 20 格）
SHOWN_FROM_DB = -60
BAR_DB = 3
# 图上的起音栏画到 60 dB（再高的截顶，表里写实际的数）：节拍上的起音多在 15–60
RISE_SHOWN_TO_DB = 60
# 行距和刻度都从这组好读的步长里挑（毫秒）
STEPS = (10, 20, 50, 100, 200, 500, 1_000, 2_000, 5_000, 10_000, 30_000, 60_000, 300_000)
TABLE_ROWS = 60
# whisper 标在唱的词上的记号
SUNG = ("♪", "♫")
# 一段不到 10 秒不估节拍：拍数太少，自相关靠不住；放大的一段也不估
TEMPO_FROM_MS = 10_000
MAJOR_TICKS = 12
COLUMNS = ("均", "峰", "低", "中", "高", "起")
# 取过帧才有的一列：画面变化
PICTURE_COLUMN = "画"
# 写了拍网格才有的一列：这一行里的拍
BEAT_COLUMN = "拍"
# 图上拍的序号隔几拍写一个，从这组步长里挑，和时间标签一样好读；不按小节挑，不替 agent 定拍号
BEAT_STEPS = (1, 2, 5, 10, 20, 50, 100, 200, 500, 1_000, 2_000, 5_000, 10_000)
# 拍网格的 BPM：整数、小数各最多 6 位，够写任何拍速，又挡住几千位的数（Python 转不了）
_BPM = re.compile(r"[0-9]{1,6}(?:\.[0-9]{1,6})?")
# 图上的画面变化栏按对数画，从 10 字节到 10 万字节：静止几十，动起来几百，切镜头上千到上万
PICTURE_SHOWN_BYTES = (10, 100_000)


@dataclass(frozen=True)
class Levels:
    """从 start_ms 起每 10 毫秒一格的均方功率：全频和低、中、高三个频段；rise 是每格的起音强度
    （三个频段的分贝比前一格涨了多少，涨的部分相加）。"""

    start_ms: int
    full: Sequence[float]
    low: Sequence[float]
    mid: Sequence[float]
    high: Sequence[float]
    rise: Sequence[float]


@dataclass(frozen=True)
class Row:
    start_ms: int
    mean_db: float
    peak_db: float
    low_db: float
    mid_db: float
    high_db: float
    # 这一行里最强的起音（分贝）
    rise_db: float
    # 这一行里开始显示的帧，新增信息最多的那一帧有多少字节；没取帧、或没有帧在这一行开始（画面
    # 没换）为空
    picture_bytes: int | None
    # 落在这一行里的拍的序号（可能是空的）；没写拍网格为空
    beats: range | None


@dataclass(frozen=True)
class Frames:
    """取帧时逐帧量的新增信息：第 i 帧从 ms[i] 毫秒起显示（ms 递增），带来 info[i] 字节的
    新增信息。"""

    ms: Sequence[int]
    info: Sequence[int]


@dataclass(frozen=True)
class Sentence:
    # 按出现顺序从 1 编号，图上的横条和表里用同一个号：整片转写是全片的号，单独转写一段是这一段的号
    n: int
    start_ms: int
    end_ms: int
    text: str


@dataclass(frozen=True)
class Heard:
    """转写过：用的引擎、识别出的语言、句子（可能为空）。没转写过就不给这个。

    alone_from_ms：单独转写一段时从哪开始听，句子只是这一段的；整片转写的是 None。"""

    engine: str
    language: str | None
    sentences: list[Sentence]
    alone_from_ms: int | None = None


@dataclass(frozen=True)
class Tempo:
    """一个节拍的周期候选：第 n 拍 = first_ms + n × 60000 / bpm 毫秒。"""

    bpm: float
    # 这一段开头之后网格上的第一个点（拍网格的原点）。网格比真实拍点早约 10 毫秒，正好压在开头
    # （含 0:00）的那一拍会估到开头之前，是 n = -1 那一拍
    first_ms: int
    # 起音的自相关在这个周期上的系数：越大，这个周期越明显
    strength: float


class GridError(ValueError):
    """拍网格（--grid）写得不对：消息说明错在哪。"""


@dataclass(frozen=True)
class Grid:
    """agent 从节拍候选里选定的拍网格：第 n 拍 = first_ms + n × 60000 / bpm 毫秒，和 Tempo 同一个
    定义，之前的拍是负数。候选的 BPM 和第 0 拍原样写回（112.81@0:00.401）就是它。BPM 按写的十进制
    数精确记成分数，拍落在哪一行不受浮点舍入左右。"""

    bpm: Fraction
    first_ms: int

    @property
    def period(self) -> Fraction:
        """一拍多少毫秒。"""
        return Fraction(60_000) / self.bpm

    def beats(self, start_ms: int, end_ms: int) -> range:
        """落在 [start_ms, end_ms) 里的拍的序号。"""
        return range(
            math.ceil((start_ms - self.first_ms) / self.period),
            math.ceil((end_ms - self.first_ms) / self.period),
        )

    def ms(self, n: int) -> float:
        return float(self.first_ms + n * self.period)


@dataclass(frozen=True)
class Beats:
    """图上的拍：lines 每个一条竖线（毫秒），labels 是写了序号的拍（毫秒、序号），note 是写序号的
    那一栏的名字（英文）。"""

    lines: list[float]
    labels: list[tuple[float, int]]
    note: str


@dataclass(frozen=True)
class Ticks:
    # 每一行一条细线（一分钟就是每秒一条）；major 上写 labels
    minor: list[int]
    major: list[int]
    labels: list[str]


def titles(window: Span, minute: int | None) -> tuple[str, str]:
    """表和图的标题：一分钟的写第几分钟和覆盖哪几秒（和地图的分钟标题一样），放大的一段写
    `起..止`（和命令里写的一样）。图上只用英文和数字。"""
    if minute is None:
        return f"{span_text(window)} 的声音", span_text(window)
    first = second_id(window.start_ms // 1_000)
    last = second_id((window.end_ms - 1) // 1_000)
    return f"第 {minute} 分钟的声音（{first}–{last}）", f"minute {minute}  {first}–{last}"


def minutes(duration_ms: int) -> list[Span]:
    """每分钟一张图和一张表，和主线图 m0000 同一个分钟编号；最后一分钟截到片尾。"""
    return [
        Span(start, min(start + MINUTE_MS, duration_ms))
        for start in range(0, duration_ms, MINUTE_MS)
    ]


def row_step(span_ms: int, most: int) -> int:
    """不超过 most 格的最小步长：一分钟的表每行 1 秒，放大的一段按长短取。"""
    return _pick(span_ms, most, STEPS)


def zoom_window(span: Span, duration_ms: int) -> tuple[Span, int]:
    """放大的一段向外对齐到表的行距，终点不超过片尾；返回对齐后的一段和行距。

    这样每一行管自己的格子（不和邻行共用），行、图上的细线、文件名、打印的起止是同一段。
    """
    every = row_step(span.end_ms - span.start_ms, TABLE_ROWS)
    start = span.start_ms - span.start_ms % every
    end = min(-(-span.end_ms // every) * every, duration_ms)
    return Span(start, end), every


def label(ms: int, step_ms: int) -> str:
    """整秒的步长写成秒的编号（`0:05`），其余写精确时间（`0:05.50`）：同一张表里写法一致。"""
    if step_ms % 1_000 == 0 and ms % 1_000 == 0:
        return second_id(ms // 1_000)
    return timestamp(ms)


def ticks(axis: Span, every: int) -> Ticks:
    """图的刻度：细线和表的行距（every）一致，约 12 个标签，按标签自己的步长写。"""
    major_every = row_step(axis.end_ms - axis.start_ms, MAJOR_TICKS)
    major = _grid(axis, major_every)
    return Ticks(_grid(axis, every), major, [label(ms, major_every) for ms in major])


def rows(
    levels: Levels,
    window: Span,
    step_ms: int,
    frames: Frames | None = None,
    grid: Grid | None = None,
) -> list[Row]:
    """按 step_ms 一行汇总：均值是这一行的平均功率，峰值是其中最响的 10 毫秒，起音是其中
    最强的一格，画面变化是其中新增信息最多的一帧（取过帧才有），拍是落在这一行里的拍（写了拍网格
    才有）。"""
    out = []
    for start in range(window.start_ms, window.end_ms, step_ms):
        end = min(start + step_ms, window.end_ms)
        a, b = _cells(levels, start, end)
        full = levels.full[a:b]
        out.append(
            Row(
                start_ms=start,
                mean_db=_db(_mean(full)),
                peak_db=_db(max(full)),
                low_db=_db(_mean(levels.low[a:b])),
                mid_db=_db(_mean(levels.mid[a:b])),
                high_db=_db(_mean(levels.high[a:b])),
                rise_db=max(levels.rise[a:b]),
                picture_bytes=_most(frames, start, end) if frames is not None else None,
                beats=grid.beats(start, end) if grid is not None else None,
            )
        )
    return out


def loudest(levels: Levels, window: Span) -> tuple[int, float]:
    """窗口里最响的 10 毫秒：开始的时刻和分贝；一样响取最早的。"""
    a, b = _cells(levels, window.start_ms, window.end_ms)
    best = max(range(a, b), key=lambda i: (levels.full[i], -i))
    return levels.start_ms + best * HOP_MS, _db(levels.full[best])


def overlapping(sentences: Sequence[Sentence], window: Span) -> list[Sentence]:
    return [s for s in sentences if s.start_ms < window.end_ms and s.end_ms > window.start_ms]


def speech_status(
    engine: str,
    language: str | None,
    texts: Sequence[str],
    *,
    here: int | None = None,
    alone_from_ms: int | None = None,
) -> str:
    """转写的状态一句话，表和命令输出同一种说法；表里还写这一段有几句（here）。单独转写一段的
    （alone_from_ms）写明从哪开始听，句子都是这一段的，不再分这一段和全片。引擎把唱的词标上 ♪
    （whisper 会标），带 ♪ 的句数单独写出来：转写的多半是歌词时，agent 一眼就能看出。引擎不定一种
    语言（language 为空）就不写语言。"""
    scope = ""
    if alone_from_ms is not None:
        scope, here = f"这一段从 {timestamp(alone_from_ms)} 起单独转写，", None
    if not texts:
        return f"转写：{scope}没有识别出（{engine}）"
    count = f"{len(texts)} 句" if here is None else f"这一段 {here} 句，全片 {len(texts)} 句"
    sung = sum(1 for t in texts if any(mark in t for mark in SUNG))
    if sung:
        count += f"，其中 {sung} 句带 ♪"
    said_in = "" if language is None else f"，语言 {language}"
    return f"转写：{scope}{count}（{engine}{said_in}）"


class Picture(Enum):
    """画面变化叠没叠上；值是表和命令输出里同一句话。音频文件没有画面，不叫人先跑 prepare。"""

    OVERLAID = "画面变化：已叠进图表（每帧新增的信息，字节）"
    NOT_TAKEN = "画面变化：未取（先跑 vidoc prepare）"
    ABSENT = "画面：没有（音频文件）"

    @classmethod
    def of(cls, has_picture: bool, measured: bool) -> "Picture":
        """measured：取过帧，有逐帧的新增信息。"""
        if not has_picture:
            return cls.ABSENT
        return cls.OVERLAID if measured else cls.NOT_TAKEN


def tempo_notes(tempos: Sequence[Tempo] | None) -> tuple[str, str]:
    """节拍候选写成一句话：表里、命令输出里的中文，图上的英文。None 是不够长、没有估；空列表是
    起音全是 0 或者不成周期（一下响声、几下零星的点击）。"""
    if tempos is None:
        least = TEMPO_FROM_MS // 1_000
        return f"节拍候选：不到 {least} 秒，不估。", f"tempo: under {least} s, not estimated"
    if not tempos:
        return "节拍候选：起音没有重复的周期。", "tempo: no repeating onset period"
    zh = "；".join(
        f"{t.bpm:.2f} BPM，第 0 拍 {timestamp(t.first_ms)}，强度 {t.strength:.2f}" for t in tempos
    )
    en = ", ".join(
        f"{t.bpm:.2f} BPM from {timestamp(t.first_ms)} ({t.strength:.2f})" for t in tempos
    )
    return f"节拍候选（起音的自相关，强的在前）：{zh}。", f"tempo candidates: {en}"


def parse_grid(text: str) -> Grid:
    """`BPM@时间` 读成拍网格，和节拍候选打印的写法一样；写法不对、BPM 不合理都抛 GridError。"""
    bpm, at, when = text.partition("@")
    first = parse_time(when)
    if not at or not _BPM.fullmatch(bpm) or first is None:
        raise GridError(
            f"--grid {text}：看不懂，写成 BPM@第 0 拍的时间，"
            "和节拍候选打印的 BPM、第 0 拍一样，如 112.81@0:00.401"
        )
    rate = Fraction(bpm)
    if rate <= 0:
        raise GridError(f"--grid {text}：BPM 要大于 0")
    grid = Grid(rate, first)
    if grid.period < HOP_MS:
        raise GridError(f"--grid {text}：一拍不到 {HOP_MS} 毫秒（声音的一格），BPM 写错了")
    return grid


def bpm_text(grid: Grid) -> str:
    """BPM 照写回的数写，去掉多余的 0：表、图、命令输出、文件名同一种写法。"""
    return f"{(Decimal(grid.bpm.numerator) / grid.bpm.denominator).normalize():f}"


def grid_note(grid: Grid) -> tuple[str, str]:
    """拍网格写成一句话：表里、命令输出里的中文，图上的英文。"""
    bpm, at = bpm_text(grid), timestamp(grid.first_ms)
    return f"拍网格：{bpm} BPM，第 0 拍 {at}。", f"beats: {bpm} BPM, beat 0 at {at}"


def beat_marks(grid: Grid, axis: Span, most_lines: int) -> Beats:
    """图上的拍：每拍一条竖线；序号像时间标签一样从 BEAT_STEPS 里挑步长，不超过 MAJOR_TICKS 个。
    拍多过 most_lines（图上分不开）就只画写了序号的。"""
    every_beat = grid.beats(axis.start_ms, axis.end_ms)
    every = _pick(len(every_beat), MAJOR_TICKS, BEAT_STEPS)
    numbered = range(-(-every_beat.start // every) * every, every_beat.stop, every)
    thinned = len(every_beat) > most_lines
    note = grid_note(grid)[1]
    if every > 1:
        note += f", numbered every {every}"
    if thinned:
        note += ", lines only where numbered"
    return Beats(
        [grid.ms(n) for n in (numbered if thinned else every_beat)],
        [(grid.ms(n), n) for n in numbered],
        note,
    )


def table(
    title: str,
    chart: str,
    window: Span,
    lines: Sequence[Row],
    step_ms: int,
    peak: tuple[int, float],
    heard: Heard | None,
    picture: Picture,
    tempo_note: str | None,
    grid: Grid | None,
) -> str:
    """逐行表（Markdown）：和同名的图是同一份数据。只写这个文件的数，读法在 skill 的 audio.md。
    picture：叠上了就多一列画面变化。tempo_note：每分钟的表写节拍候选（tempo_notes），放大的一段
    不写。grid：agent 写回的拍网格，多一列这一行里的拍（一拍写序号，几拍写首尾），表头写明是哪张
    网格。"""
    said = overlapping(heard.sentences, window) if heard else []
    speech = (
        speech_status(
            heard.engine,
            heard.language,
            [x.text for x in heard.sentences],
            here=len(said),
            alone_from_ms=heard.alone_from_ms,
        )
        if heard
        else "转写：未做"
    )
    info = (
        f"图：`{chart}`。每行 {step_ms / 1000:g} 秒。"
        f"最响：{timestamp(peak[0])}，{round(peak[1])} dB。{speech}。{picture.value}。"
    )
    width = max(len(label(r.start_ms, step_ms)) for r in lines)
    # 一个汉字在终端里占两格；画面变化可到五位数，那一列宽些；拍的一列按最长的那格
    overlaid = picture is Picture.OVERLAID
    beat_cells = [_beat_cell(r.beats) for r in lines] if grid is not None else None
    beat_width = max(2, *(len(c) for c in beat_cells)) if beat_cells is not None else 0
    head = "".join(f"{'':3}{c}" for c in COLUMNS) + (f"{'':5}{PICTURE_COLUMN}" if overlaid else "")
    if beat_cells is not None:
        head += f"{'':{beat_width}}{BEAT_COLUMN}"
    body = ["时间".ljust(width - 2) + head]
    under: dict[int, list[Sentence]] = {}
    for s in said:
        at = max(s.start_ms, window.start_ms)
        under.setdefault(at - (at - window.start_ms) % step_ms, []).append(s)
    for i, r in enumerate(lines):
        values = (r.mean_db, r.peak_db, r.low_db, r.mid_db, r.high_db, r.rise_db)
        bar = "█" * max(0, round((r.mean_db - SHOWN_FROM_DB) / BAR_DB))
        cells = "".join(f"{round(v):>5}" for v in values)
        if overlaid:
            cells += f"{'-' if r.picture_bytes is None else r.picture_bytes:>7}"
        if beat_cells is not None:
            cells += f"{beat_cells[i]:>{beat_width + 2}}"
        body.append(f"{label(r.start_ms, step_ms):<{width}}{cells}  {bar}".rstrip())
        for s in under.get(r.start_ms, []):
            body.append(f"{'':{width + 2}}{_said(s)}")
    notes = "\n".join(
        [info, *([tempo_note] if tempo_note else []), *([grid_note(grid)[0]] if grid else [])]
    )
    return f"# {title}\n\n{notes}\n\n```text\n" + "\n".join(body) + "\n```\n"


def transcript(heard: Heard) -> str:
    """纯转写（audio/speech.md）：状态一句，下面全片一句一行，编号和写法和表里的一样。只看人声时
    读它，不用翻声音表；只写事实，读法在 skill。"""
    status = speech_status(heard.engine, heard.language, [s.text for s in heard.sentences])
    lines = "\n".join(_said(s) for s in heard.sentences)
    return f"# 转写\n\n{status}。\n" + (f"\n```text\n{lines}\n```\n" if lines else "")


def _said(s: Sentence) -> str:
    """一句话：编号、起止、文字。起止原样写回 vidoc audio 就放大这一句。"""
    return f"[{s.n}] {span_text(Span(s.start_ms, s.end_ms))} {s.text}"


def _pick(count: int, most: int, steps: Sequence[int]) -> int:
    """steps 里第一个能把 count 分成不超过 most 份的步长；都不够就用最大的。"""
    return next((s for s in steps if math.ceil(count / s) <= most), steps[-1])


def _beat_cell(beats: range | None) -> str:
    """一行里的拍：一拍写序号，几拍写首尾，没有拍空着。"""
    if not beats:
        return ""
    return f"{beats[0]}" if len(beats) == 1 else f"{beats[0]}–{beats[-1]}"


def _grid(window: Span, every: int) -> list[int]:
    first = -(-window.start_ms // every) * every
    return list(range(first, window.end_ms + 1, every))


def _most(frames: Frames, start_ms: int, end_ms: int) -> int | None:
    """[start_ms, end_ms) 里开始显示的帧，新增信息最多的一帧；一帧都没有为空。"""
    a, b = bisect_left(frames.ms, start_ms), bisect_left(frames.ms, end_ms)
    return max(frames.info[a:b]) if a < b else None


def _cells(levels: Levels, start_ms: int, end_ms: int) -> tuple[int, int]:
    """[start_ms, end_ms) 是 levels 的哪几格。没盖住是调用方算错了：缺的部分不能当成静音。"""
    a = (start_ms - levels.start_ms) // HOP_MS
    b = -(-(end_ms - levels.start_ms) // HOP_MS)
    if a < 0 or b > len(levels.full) or a >= b:
        raise ValueError(f"分析结果没有盖住 {start_ms}..{end_ms} 毫秒")
    return a, b


def _mean(values: Sequence[float]) -> float:
    return sum(values) / len(values)


def _db(power: float) -> float:
    return max(FLOOR_DB, 10 * math.log10(power)) if power > 0 else FLOOR_DB
