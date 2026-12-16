"""声音图表这一步的外壳：读对齐好的音轨，每分钟画一张图、排一张逐秒表，转写过就叠上人声；
按需把一段放大。只动 audio/ 里自己生成的文件，音轨是声音这一步的。"""

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from vidoc import contract_io
from vidoc.split.probe import contract as probe_contract
from vidoc.split.sound import contract as sound_contract
from vidoc.split.speech import contract as speech_contract
from vidoc.timeline.ids import Span
from vidoc.watch.audio import contract as out
from vidoc.watch.audio import core
from vidoc.watch.audio.impl import bands, chart

log = logging.getLogger(__name__)
# 画图的细格不超过这么多：一分钟约 50 毫秒一格，比 1568 像素宽的图略密
CHART_CELLS = 1_200


@dataclass(frozen=True)
class Zoomed:
    window: Span
    # 表的每一行多长
    step_ms: int
    chart: Path
    table: Path


def run(workdir: Path, cache: Path) -> out.Audio:
    """cache：matplotlib 的字体缓存放在哪。"""
    source = contract_io.read(workdir / probe_contract.FILE, probe_contract.Source)
    heard = _heard(workdir)
    for old in (workdir / out.DIR).glob("m[0-9][0-9][0-9][0-9].*"):
        old.unlink()  # 上一次的每分钟图表：这次整套重画
    minutes = []
    for minute, window in enumerate(core.minutes(source.duration_ms)):
        axis = Span(window.start_ms, window.start_ms + core.MINUTE_MS)
        chart_file, table_file = out.minute_files(minute)
        ms, db = _render(workdir, window, axis, minute, heard, chart_file, table_file, cache)
        minutes.append(out.Minute(
            minute=minute, chart=chart_file, table=table_file,
            loudest_ms=ms, loudest_db=round(db, 1),
        ))  # fmt: skip
    speech = (
        out.Speech(engine=heard.engine, language=heard.language, sentences=len(heard.sentences))
        if heard
        else None
    )
    audio = out.Audio(minutes=minutes, speech=speech)
    contract_io.write(workdir / out.FILE, audio)
    log.info("声音图表完成 minutes=%d speech=%s", len(minutes), speech is not None)
    return audio


def zoom(workdir: Path, windows: Sequence[Span], cache: Path) -> list[Zoomed]:
    """把每一段放大成一张图和一张表。不记增量戳：同样的时间段再跑一次覆盖同一个文件。"""
    heard = _heard(workdir)
    done = []
    for window in windows:
        chart_file, table_file = out.zoom_files(window.start_ms, window.end_ms)
        _render(workdir, window, window, None, heard, chart_file, table_file, cache)
        step = core.step(window.end_ms - window.start_ms, core.TABLE_ROWS)
        done.append(Zoomed(window, step, workdir / chart_file, workdir / table_file))
    return done


def _render(
    workdir: Path,
    window: Span,
    axis: Span,
    minute: int | None,
    heard: core.Heard | None,
    chart_file: str,
    table_file: str,
    cache: Path,
) -> tuple[int, float]:
    """画一张图、排一张表，返回最响的时刻和分贝。行距按横轴算：最后一分钟不满也是每行 1 秒。"""
    sound = contract_io.read(workdir / sound_contract.FILE, sound_contract.Sound)
    levels = bands.measure(workdir / sound.track, window)
    span = axis.end_ms - axis.start_ms
    table_step, fine = core.step(span, core.TABLE_ROWS), core.step(span, CHART_CELLS)
    peak = core.loudest(levels, window)
    zh, en = core.titles(window, minute)
    text = core.table(
        zh, Path(chart_file).name, window, core.rows(levels, window, table_step), table_step,
        peak, heard,
    )  # fmt: skip
    contract_io.write_text(workdir / table_file, text)
    said = core.overlapping(heard.sentences, axis) if heard else None
    plot = chart.Plot(
        en, window, axis, core.rows(levels, window, fine), fine, core.ticks(axis), peak, said
    )
    chart.draw(plot, workdir / chart_file, cache)
    return peak


def _heard(workdir: Path) -> core.Heard | None:
    """转写过就有 speech.json；句子全片编号，图和表用同一个号。"""
    path = workdir / speech_contract.FILE
    if not path.exists():
        return None
    speech = contract_io.read(path, speech_contract.Speech)
    lines = [(s.start_ms, s.end_ms, s.text) for s in speech.sentences]
    return core.Heard(speech.engine, speech.language, core.number(lines))
