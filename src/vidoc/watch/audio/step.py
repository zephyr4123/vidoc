"""声音图表这一步的外壳：读对齐好的音轨，每分钟画一张图、排一张逐秒表，写上节拍候选，取过帧就叠上
画面变化，转写过整片就叠上转写；全片再估一次节拍候选；按需把一段放大，写了拍网格就标上拍。另写给
agent 读的转写全文（speech/）。只动 audio/ 里自己生成的文件，音轨是声音这一步的。"""

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel

from vidoc import contract_io
from vidoc.contract_io import ContractError
from vidoc.split.frames import contract as frames_contract
from vidoc.split.probe import contract as probe_contract
from vidoc.split.sound import contract as sound_contract
from vidoc.split.speech import contract as speech_contract
from vidoc.timeline.ids import Span
from vidoc.views import Views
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


@dataclass(frozen=True)
class _Overlay:
    """叠在声音上的：转写（转写过整片才有）和画面变化（逐秒浏览过才有；音频文件没有画面）。"""

    heard: core.Heard | None
    # 叠上的 speech.json 的内容指纹，记进 audio.json
    speech: str | None
    frames: core.Frames | None
    picture: core.Picture


def overlays(workdir: Path) -> list[str]:
    """叠在声音上的东西的记录（相对视频目录）：转写过整片就有 speech.json，逐秒浏览过就有逐帧的
    新增信息。图表的增量戳、放大的版本都按它们算，画的时候也只读它们。"""
    return [f for f in (speech_contract.FILE, frames_contract.INFO_FILE) if (workdir / f).exists()]


def run(workdir: Path) -> out.Audio:
    source = contract_io.read(workdir / probe_contract.FILE, probe_contract.Source)
    track, overlay = _track(workdir), _overlay(workdir, source)
    for old in (workdir / out.DIR).glob("[mr][0-9]*"):
        old.unlink()  # 上一次的图表（每分钟的、放大的）：这次整套重画，放大的可能写着旧的转写状态
    (workdir / out.OLD_SPEECH).unlink(missing_ok=True)  # 旧版的转写全文，现在在 speech/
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
        speech=overlay.speech,
        picture=overlay.frames is not None,
    )  # fmt: skip
    contract_io.write(workdir / out.FILE, audio)
    log.info(
        "声音图表完成 minutes=%d speech=%s picture=%s",
        len(minutes), overlay.heard is not None, overlay.frames is not None,
    )  # fmt: skip
    return audio


def zoom(
    workdir: Path, spans: Sequence[Span], grid: core.Grid | None, views: Views
) -> list[Zoomed]:
    """把每一段放大成一张图和一张表；grid 是 agent 写回的拍网格，标在每一段上。起止先对齐到行距：
    写法不同、对齐后一样就是同一个文件（和同样的网格），版本一致就直接返回，不再算、不再画。"""
    source = contract_io.read(workdir / probe_contract.FILE, probe_contract.Source)
    track, overlay = _track(workdir), _overlay(workdir, source)
    done = []
    for span in spans:
        window, _ = core.zoom_window(span, source.duration_ms)
        # 表的行距按对齐后的一段算，和画表时同一个数
        every = core.row_step(window.end_ms - window.start_ms, core.TABLE_ROWS)
        chart_file, table_file = out.zoom_files(window.start_ms, window.end_ms, _suffix(grid))
        if not (views.current(chart_file) and views.current(table_file)):
            for file in (chart_file, table_file):
                views.redraw(file)
            _render(
                workdir, bands.measure(track, window), window, window, overlay,
                (chart_file, table_file), minute=None, tempo_notes=None, grid=grid,
            )  # fmt: skip
            for file in (chart_file, table_file):
                views.done(file)
        done.append(Zoomed(window, every, workdir / chart_file, workdir / table_file))
    return done


def transcript(workdir: Path, key: str, speech: speech_contract.Speech, span: Span | None) -> Path:
    """给 agent 读的转写全文：一次转写一份，名字是转写的名字。span：只听了这一段。"""
    path = workdir / out.transcript_file(key)
    path.parent.mkdir(exist_ok=True)
    contract_io.write_text(path, core.transcript(_heard_of(speech), span))
    return path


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


def _suffix(grid: core.Grid | None) -> str:
    """标了拍网格的放大另存一份，名字后面带上网格：换一张网格、不标网格，都不互相覆盖。"""
    return f"_g{core.bpm_text(grid)}-{grid.first_ms}" if grid else ""


def _track(workdir: Path) -> bands.Track:
    sound = contract_io.read(workdir / sound_contract.FILE, sound_contract.Sound)
    return bands.Track(workdir / sound.track)


def _overlay(workdir: Path, source: probe_contract.Source) -> _Overlay:
    speech = _readable(workdir, speech_contract.FILE, speech_contract.Speech)
    info = _readable(workdir, frames_contract.INFO_FILE, frames_contract.Info)
    frames = None if info is None else core.Frames(info.ms, info.info)
    return _Overlay(
        heard=None if speech is None else _heard_of(speech),
        speech=None if speech is None else contract_io.digest(workdir / speech_contract.FILE),
        frames=frames,
        picture=core.Picture.of(source.has_picture, frames is not None),
    )


def _readable[M: BaseModel](workdir: Path, name: str, model: type[M]) -> M | None:
    """叠上去的一样记录（见 overlays）。旧版 vidoc 的格式读不了就不叠，图表照画：地图把这一层记作
    旧版，那一层再跑一次就按新版重写。"""
    if name not in overlays(workdir):
        return None
    try:
        return contract_io.read(workdir / name, model)
    except ContractError as e:
        log.warning("%s 读不了，不叠：%s", name, e)
        return None


def _heard_of(speech: speech_contract.Speech) -> core.Heard:
    """句子按出现顺序编号，图和表用同一个号。"""
    sentences = [
        core.Sentence(n, s.start_ms, s.end_ms, s.text) for n, s in enumerate(speech.sentences, 1)
    ]
    return core.Heard(speech.engine, speech.language, sentences)
