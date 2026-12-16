"""声音图表这一步的外壳：读对齐好的音轨，每分钟画一张图、排一张逐秒表，写上节拍候选，取过帧就叠上
画面变化，转写过就叠上转写；全片再估一次节拍候选；按需把一段放大，写了拍网格就标上拍，单独转写过
就叠上这一段自己的句子。只动 audio/ 里自己生成的文件，音轨是声音这一步的。"""

import logging
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from vidoc import contract_io
from vidoc.split.frames import contract as frames_contract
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
    # 这一段单独转写出的（写了 --speech 才有）
    alone: core.Heard | None


@dataclass(frozen=True)
class _Overlay:
    """叠在声音上的：转写（转写过才有）和画面变化（取过帧才有；音频文件没有画面）。"""

    heard: core.Heard | None
    frames: core.Frames | None
    picture: core.Picture


def run(workdir: Path) -> out.Audio:
    source = contract_io.read(workdir / probe_contract.FILE, probe_contract.Source)
    track, overlay = _track(workdir), _overlay(workdir, source)
    for old in (workdir / out.DIR).glob("[mr][0-9]*"):
        old.unlink()  # 上一次的图表（每分钟的、放大的）：这次整套重画，放大的可能写着旧的转写状态
    said = workdir / out.SPEECH
    if overlay.heard is None:
        said.unlink(missing_ok=True)
    else:
        contract_io.write_text(said, core.transcript(overlay.heard))
    minutes: list[out.Minute] = []
    # 每分钟的起音接起来就是全片的：每个窗口的第一格都和它前面那一格比
    rise: list[float] = []
    for minute, window in enumerate(core.minutes(source.duration_ms)):
        levels = bands.measure(track, window)
        rise += levels.rise
        axis = Span(window.start_ms, window.start_ms + core.MINUTE_MS)
        notes = core.tempo_notes(_tempo(levels.rise, window))
        chart_file, table_file = out.minute_files(minute)
        (ms, db), _ = _render(
            workdir, levels, window, axis, overlay, (chart_file, table_file),
            minute=minute, tempo_notes=notes, grid=None,
        )  # fmt: skip
        minutes.append(out.Minute(
            minute=minute, chart=chart_file, table=table_file, loudest_ms=ms, loudest_db=db,
        ))  # fmt: skip
    whole = _tempo(rise, Span(0, source.duration_ms))
    audio = out.Audio(
        minutes=minutes,
        tempo=None if whole is None else [
            out.Tempo(bpm=t.bpm, first_ms=t.first_ms, strength=t.strength) for t in whole
        ],
    )  # fmt: skip
    contract_io.write(workdir / out.FILE, audio)
    log.info(
        "声音图表完成 minutes=%d speech=%s picture=%s",
        len(minutes), overlay.heard is not None, overlay.frames is not None,
    )  # fmt: skip
    return audio


def zoom(
    workdir: Path,
    spans: Sequence[Span],
    grid: core.Grid | None,
    alone: Sequence[speech_contract.Speech] | None,
) -> list[Zoomed]:
    """把每一段放大成一张图和一张表；grid 是 agent 写回的拍网格，标在每一段上。alone：每一段单独
    转写出的句子（和 spans 一一对应），代替整片的转写叠在这一段上。不记增量戳：同样的时间段（同样
    的网格、同样的起点）再跑一次覆盖同一个文件。"""
    source = contract_io.read(workdir / probe_contract.FILE, probe_contract.Source)
    track, overlay = _track(workdir), _overlay(workdir, source)
    heard: list[core.Heard | None] = [None] * len(spans)
    if alone is not None:
        heard = [_heard_of(s, span.start_ms) for s, span in zip(alone, spans, strict=True)]
    done = []
    for span, own in zip(spans, heard, strict=True):
        window, _ = core.zoom_window(span, source.duration_ms)
        suffix = _suffix(grid, None if own is None else own.alone_from_ms)
        files = out.zoom_files(window.start_ms, window.end_ms, suffix)
        levels = bands.measure(track, window)
        layered = overlay if own is None else replace(overlay, heard=own)
        _, every = _render(
            workdir, levels, window, window, layered, files,
            minute=None, tempo_notes=None, grid=grid,
        )  # fmt: skip
        done.append(Zoomed(window, every, workdir / files[0], workdir / files[1], own))
    return done


def _tempo(rise: Sequence[float], window: Span) -> list[core.Tempo] | None:
    """一段的节拍候选；不到 TEMPO_FROM_MS 不估。"""
    if window.end_ms - window.start_ms < core.TEMPO_FROM_MS:
        return None
    return tempo.candidates(rise, window.start_ms)


def _render(
    workdir: Path,
    levels: core.Levels,
    window: Span,
    axis: Span,
    overlay: _Overlay,
    files: tuple[str, str],
    *,
    minute: int | None,
    tempo_notes: tuple[str, str] | None,
    grid: core.Grid | None,
) -> tuple[tuple[int, float], int]:
    """画一张图、排一张表，返回最响的时刻和分贝、表的行距。行距按横轴算：最后一分钟不满也是
    每行 1 秒；放大的一段已对齐到它的行距。tempo_notes：每分钟的节拍候选（中文、英文），放大的
    一段没有。grid：放大时 agent 写回的拍网格，每分钟的图表没有。"""
    chart_file, table_file = files
    span = axis.end_ms - axis.start_ms
    every, fine = core.row_step(span, core.TABLE_ROWS), core.row_step(span, chart.CELLS)
    peak = core.loudest(levels, window)
    zh, en = core.titles(window, minute)
    tempo_zh, tempo_en = tempo_notes or (None, None)
    heard, frames = overlay.heard, overlay.frames
    text = core.table(
        title=zh,
        chart=Path(chart_file).name,
        window=window,
        lines=core.rows(levels, window, every, frames, grid),
        step_ms=every,
        peak=peak,
        heard=heard,
        picture=overlay.picture,
        tempo_note=tempo_zh,
        grid=grid,
    )
    contract_io.write_text(workdir / table_file, text)
    plot = chart.Plot(
        title=en,
        window=window,
        axis=axis,
        lines=core.rows(levels, window, fine, frames),
        step_ms=fine,
        ticks=core.ticks(axis, every),
        peak=peak,
        sentences=core.overlapping(heard.sentences, axis) if heard else None,
        picture=frames is not None,
        tempo_note=tempo_en,
        beats=core.beat_marks(grid, axis, chart.BEAT_LINES) if grid else None,
    )
    chart.draw(plot, workdir / chart_file)
    return peak, every


def _suffix(grid: core.Grid | None, alone_from_ms: int | None) -> str:
    """标了拍网格、单独转写过的放大各另存一份，名字后面带上网格、`_s` 和开始听的毫秒数：换一张网格、
    不标网格、转不转写，都不互相覆盖；起点只差零点几秒也会对齐到同一段放大，结果却可能差很多，
    所以起点也写进名字。"""
    marked = f"_g{core.bpm_text(grid)}-{grid.first_ms}" if grid else ""
    return marked + ("" if alone_from_ms is None else f"_s{alone_from_ms}")


def _track(workdir: Path) -> bands.Track:
    sound = contract_io.read(workdir / sound_contract.FILE, sound_contract.Sound)
    return bands.Track(workdir / sound.track)


def _overlay(workdir: Path, source: probe_contract.Source) -> _Overlay:
    frames = _frames(workdir)
    return _Overlay(
        _heard(workdir), frames, core.Picture.of(source.has_picture, frames is not None)
    )


def _frames(workdir: Path) -> core.Frames | None:
    """取过帧就有逐帧的新增信息。"""
    path = workdir / frames_contract.INFO_FILE
    if not path.exists():
        return None
    info = contract_io.read(path, frames_contract.Info)
    return core.Frames(info.ms, info.info)


def _heard(workdir: Path) -> core.Heard | None:
    """转写过就有 speech.json。"""
    path = workdir / speech_contract.FILE
    if not path.exists():
        return None
    return _heard_of(contract_io.read(path, speech_contract.Speech))


def _heard_of(speech: speech_contract.Speech, alone_from_ms: int | None = None) -> core.Heard:
    """句子按出现顺序编号，图和表用同一个号；alone_from_ms：单独转写一段时从哪开始听。"""
    sentences = [
        core.Sentence(n, s.start_ms, s.end_ms, s.text) for n, s in enumerate(speech.sentences, 1)
    ]
    return core.Heard(speech.engine, speech.language, sentences, alone_from_ms)
