"""声音图表这一步的外壳：读对齐好的音轨，每分钟画一张图、排一张逐秒表，写上节拍候选，转写过就
叠上转写；按需把一段放大。只动 audio/ 里自己生成的文件，音轨是声音这一步的。"""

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
from vidoc.watch.audio.impl import bands, chart, tempo

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Zoomed:
    # 对齐到行距之后的一段
    window: Span
    # 表的每一行多长
    step_ms: int
    chart: Path
    table: Path


def run(workdir: Path) -> out.Audio:
    source = contract_io.read(workdir / probe_contract.FILE, probe_contract.Source)
    track, heard = _track(workdir), _heard(workdir)
    for old in (workdir / out.DIR).glob("[mr][0-9]*"):
        old.unlink()  # 上一次的图表（每分钟的、放大的）：这次整套重画，放大的可能写着旧的转写状态
    minutes = []
    for minute, window in enumerate(core.minutes(source.duration_ms)):
        axis = Span(window.start_ms, window.start_ms + core.MINUTE_MS)
        chart_file, table_file = out.minute_files(minute)
        (ms, db), _ = _render(workdir, track, window, axis, minute, heard, chart_file, table_file)
        minutes.append(out.Minute(
            minute=minute, chart=chart_file, table=table_file, loudest_ms=ms, loudest_db=db,
        ))  # fmt: skip
    audio = out.Audio(minutes=minutes)
    contract_io.write(workdir / out.FILE, audio)
    log.info("声音图表完成 minutes=%d speech=%s", len(minutes), heard is not None)
    return audio


def zoom(workdir: Path, spans: Sequence[Span]) -> list[Zoomed]:
    """把每一段放大成一张图和一张表。不记增量戳：同样的时间段再跑一次覆盖同一个文件。"""
    source = contract_io.read(workdir / probe_contract.FILE, probe_contract.Source)
    track, heard = _track(workdir), _heard(workdir)
    done = []
    for span in spans:
        window, _ = core.zoom_window(span, source.duration_ms)
        chart_file, table_file = out.zoom_files(window.start_ms, window.end_ms)
        _, every = _render(workdir, track, window, window, None, heard, chart_file, table_file)
        done.append(Zoomed(window, every, workdir / chart_file, workdir / table_file))
    return done


def _render(
    workdir: Path,
    track: Path,
    window: Span,
    axis: Span,
    minute: int | None,
    heard: core.Heard | None,
    chart_file: str,
    table_file: str,
) -> tuple[tuple[int, float], int]:
    """画一张图、排一张表，返回最响的时刻和分贝、表的行距。行距按横轴算：最后一分钟不满也是
    每行 1 秒；放大的一段已对齐到它的行距。每分钟的估节拍候选，放大的一段不估。"""
    levels = bands.measure(track, window)
    span = axis.end_ms - axis.start_ms
    every, fine = core.row_step(span, core.TABLE_ROWS), core.row_step(span, chart.CELLS)
    peak = core.loudest(levels, window)
    zh, en = core.titles(window, minute)
    beat_zh, beat_en = None, None
    if minute is not None:
        long_enough = window.end_ms - window.start_ms >= core.TEMPO_FROM_MS
        found = tempo.candidates(levels.rise, window.start_ms) if long_enough else None
        beat_zh, beat_en = core.tempo_notes(found)
    text = core.table(
        zh, Path(chart_file).name, window, core.rows(levels, window, every), every, peak, heard,
        beat_zh,
    )  # fmt: skip
    contract_io.write_text(workdir / table_file, text)
    said = core.overlapping(heard.sentences, axis) if heard else None
    plot = chart.Plot(
        en, window, axis, core.rows(levels, window, fine), fine, core.ticks(axis, every), peak,
        said, beat_en,
    )  # fmt: skip
    chart.draw(plot, workdir / chart_file)
    return peak, every


def _track(workdir: Path) -> Path:
    sound = contract_io.read(workdir / sound_contract.FILE, sound_contract.Sound)
    return workdir / sound.track


def _heard(workdir: Path) -> core.Heard | None:
    """转写过就有 speech.json；句子全片按出现顺序编号，图和表用同一个号。"""
    path = workdir / speech_contract.FILE
    if not path.exists():
        return None
    speech = contract_io.read(path, speech_contract.Speech)
    sentences = [
        core.Sentence(n, s.start_ms, s.end_ms, s.text) for n, s in enumerate(speech.sentences, 1)
    ]
    return core.Heard(speech.engine, speech.language, sentences)
