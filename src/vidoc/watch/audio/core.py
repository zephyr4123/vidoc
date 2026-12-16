"""声音图表的纯逻辑：一张图、一张表覆盖哪段时间，行距和刻度怎么取，每行的分贝，转写挂在哪一行。

输入是每 10 毫秒一格的均方功率（线性，满幅正弦约 0.5），由 impl/bands.py 从音轨算出；
这里只做加减、取对数和排版。时间写法全部来自 timeline，和画面同一条时间轴。
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass

from vidoc.timeline.ids import Span, second_id, span_text, timestamp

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
class Tempo:
    """一个节拍的周期候选：第 n 拍 = first_ms + n × 60000 / bpm 毫秒。"""

    bpm: float
    # 这一段里第一拍的时刻（拍网格的原点）
    first_ms: int
    # 起音的自相关在这个周期上的系数：越大，这个周期越明显
    strength: float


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
    for s in STEPS:
        if math.ceil(span_ms / s) <= most:
            return s
    return STEPS[-1]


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


def rows(levels: Levels, window: Span, step_ms: int) -> list[Row]:
    """按 step_ms 一行汇总：均值是这一行的平均功率，峰值是其中最响的 10 毫秒，起音是其中
    最强的一格。"""
    out = []
    for start in range(window.start_ms, window.end_ms, step_ms):
        a, b = _cells(levels, start, min(start + step_ms, window.end_ms))
        full = levels.full[a:b]
        out.append(
            Row(
                start,
                _db(_mean(full)),
                _db(max(full)),
                _db(_mean(levels.low[a:b])),
                _db(_mean(levels.mid[a:b])),
                _db(_mean(levels.high[a:b])),
                max(levels.rise[a:b]),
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
    engine: str, language: str | None, texts: Sequence[str], here: int | None = None
) -> str:
    """转写的状态一句话，表和命令输出同一种说法；表里还写这一段有几句（here）。whisper 把唱的词
    标上 ♪，带 ♪ 的句数单独写出来：转写的多半是歌词时，agent 一眼就能看出。"""
    if not texts:
        return f"转写：没有识别出（{engine}）"
    count = f"{len(texts)} 句" if here is None else f"这一段 {here} 句，全片 {len(texts)} 句"
    sung = sum(1 for t in texts if any(mark in t for mark in SUNG))
    if sung:
        count += f"，其中 {sung} 句带 ♪"
    return f"转写：{count}（{engine}，语言 {language}）"


def tempo_notes(tempos: Sequence[Tempo] | None) -> tuple[str, str]:
    """节拍候选写成一句话：表里的中文、图上的英文。None 是这一段不到 10 秒、没有估。"""
    if tempos is None:
        return "节拍候选：这一段不到 10 秒，不估。", "tempo: under 10 s, not estimated"
    if not tempos:
        return "节拍候选：没有起音。", "tempo: no onsets"
    zh = "；".join(
        f"{t.bpm:.2f} BPM，第一拍 {timestamp(t.first_ms)}，强度 {t.strength:.2f}" for t in tempos
    )
    en = ", ".join(
        f"{t.bpm:.2f} BPM from {timestamp(t.first_ms)} ({t.strength:.2f})" for t in tempos
    )
    return f"节拍候选（起音的自相关，强的在前）：{zh}。", f"tempo candidates: {en}"


def table(
    title: str,
    chart: str,
    window: Span,
    lines: Sequence[Row],
    step_ms: int,
    peak: tuple[int, float],
    heard: Heard | None,
    tempo: str | None,
) -> str:
    """逐行表（Markdown）：和同名的图是同一份数据。只写这个视频的数，读法在 skill 的 audio.md。
    tempo：每分钟的表写节拍候选（tempo_notes），放大的一段不写。"""
    said = overlapping(heard.sentences, window) if heard else []
    speech = (
        speech_status(heard.engine, heard.language, [x.text for x in heard.sentences], len(said))
        if heard
        else "转写：未做"
    )
    info = (
        f"图：`{chart}`。每行 {step_ms / 1000:g} 秒。"
        f"最响：{timestamp(peak[0])}，{round(peak[1])} dB。{speech}。"
    )
    width = max(len(label(r.start_ms, step_ms)) for r in lines)
    # 两个汉字在终端里占四格
    body = ["时间".ljust(width - 2) + "".join(f"{'':3}{c}" for c in COLUMNS)]
    under: dict[int, list[Sentence]] = {}
    for s in said:
        at = max(s.start_ms, window.start_ms)
        under.setdefault(at - (at - window.start_ms) % step_ms, []).append(s)
    for r in lines:
        values = (r.mean_db, r.peak_db, r.low_db, r.mid_db, r.high_db, r.rise_db)
        bar = "█" * max(0, round((r.mean_db - SHOWN_FROM_DB) / BAR_DB))
        cells = "".join(f"{round(v):>5}" for v in values)
        body.append(f"{label(r.start_ms, step_ms):<{width}}{cells}  {bar}".rstrip())
        for s in under.get(r.start_ms, []):
            sentence = span_text(Span(s.start_ms, s.end_ms))
            body.append(f"{'':{width + 2}}[{s.n}] {sentence} {s.text}")
    notes = f"{info}\n{tempo}" if tempo else info
    return f"# {title}\n\n{notes}\n\n```text\n" + "\n".join(body) + "\n```\n"


def _grid(window: Span, every: int) -> list[int]:
    first = -(-window.start_ms // every) * every
    return list(range(first, window.end_ms + 1, every))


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
