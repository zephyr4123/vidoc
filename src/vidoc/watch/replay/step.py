"""还原这一步的外壳：把 AI 看到的格子按原节奏拼回视频，和原视频逐帧比。只用来验证切分。"""

import logging
import shutil
import statistics
import time
from collections.abc import Iterator
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from vidoc import contract_io, video
from vidoc.split.frames import contract as frames_contract
from vidoc.split.probe import contract as probe_contract
from vidoc.watch.grid import contract as grid_contract
from vidoc.watch.replay import contract as out
from vidoc.watch.replay.core import Holder, claude_tokens, worst
from vidoc.watch.replay.impl import pyav_compose as impl

log = logging.getLogger(__name__)

WORST_MOMENTS = 10


@dataclass(frozen=True)
class Kept:
    frame: int
    ms: int
    id: str
    sheet: str
    box: tuple[int, int, int, int]
    main: bool


@dataclass
class Score:
    index: int
    ms: int
    shown: Kept
    kept: float
    ai: float
    main_only: float


class Panels:
    """后两栏的画面。

    保留帧原图就是原视频的那一帧：解码时顺路记下最近的一张，不另存图。
    第一张保留帧之前的画面也显示第一张，它在开始前单独取好。
    """

    def __init__(
        self, workdir: Path, size: tuple[int, int], first: int, first_panel: np.ndarray
    ) -> None:
        self._workdir = workdir
        self._size = size
        self._first = (first, first_panel)
        self._latest = self._first
        self._ai: dict[int, np.ndarray] = {}

    def remember(self, index: int, panel: np.ndarray) -> None:
        self._latest = (index, panel)

    def kept(self, k: Kept) -> np.ndarray:
        for index, panel in (self._latest, self._first):
            if index == k.frame:
                return panel
        raise RuntimeError(f"保留帧 {k.frame} 还没解到：解码顺序和保留帧的顺序对不上")

    def ai(self, k: Kept) -> np.ndarray:
        if k.frame not in self._ai:
            if len(self._ai) > 8:
                self._ai.clear()
            crop = impl.load(self._workdir / k.sheet).crop(k.box)
            self._ai[k.frame] = impl.image_panel(crop, self._size)
        return self._ai[k.frame]


class Original:
    """原视频这一栏：每次从头解一遍，遇到保留帧顺路交给 Panels 记下。"""

    def __init__(
        self, source: probe_contract.Source, size: tuple[int, int], kept: set[int]
    ) -> None:
        picture = source.picture()
        self._path = Path(source.path)
        self._stream = picture.index
        self._rotation = picture.rotation
        self._size = size
        self._kept = kept

    def panel_of(self, index: int) -> np.ndarray:
        with closing(video.frames(self._path, self._stream)) as decoded:
            for frame in decoded:
                if frame.index == index:
                    return self._panel(frame)
        raise RuntimeError(f"原视频里找不到第 {index} 帧")

    def frames(self, panels: Panels) -> Iterator[tuple[video.Frame, np.ndarray]]:
        for frame in video.frames(self._path, self._stream):
            panel = self._panel(frame)
            if frame.index in self._kept:
                panels.remember(frame.index, panel)
            yield frame, panel

    def _panel(self, frame: video.Frame) -> np.ndarray:
        return video.upright(frame.raw, self._rotation, *self._size)


def run(workdir: Path) -> out.Report:
    source = contract_io.read(workdir / probe_contract.FILE, probe_contract.Source)
    frames = contract_io.read(workdir / frames_contract.FILE, frames_contract.Frames)
    sheets = contract_io.read(workdir / grid_contract.FILE, grid_contract.Sheets)
    replay_dir = workdir / out.DIR
    if replay_dir.exists():
        shutil.rmtree(replay_dir)
    replay_dir.mkdir()

    started = time.perf_counter()
    kept_all = _kept_cells(sheets)
    by_all = Holder([(k.frame, k) for k in kept_all.values()])
    by_main = Holder([(k.frame, k) for k in kept_all.values() if k.main])
    size = impl.panel_size(frames.width, frames.height)
    original = Original(source, size, set(kept_all))
    first = min(kept_all)
    panels = Panels(workdir, size, first, original.panel_of(first))
    composer = impl.Composer(size, columns=3)

    def render(frame: video.Frame, panel: np.ndarray) -> tuple[np.ndarray, Score]:
        shown, main = by_all.at(frame.index), by_main.at(frame.index)
        kept_panel, ai_panel = panels.kept(shown), panels.ai(shown)
        score = Score(
            frame.index, frame.ms, shown,
            kept=impl.ssim(panel, kept_panel),
            ai=impl.ssim(panel, ai_panel),
            main_only=impl.ssim(panel, panels.ai(main)),
        )  # fmt: skip
        headers = [
            f"ORIGINAL  {frame.ms / 1000:.3f}s",
            f"KEPT {shown.id} @{shown.ms / 1000:.2f}s  ssim {score.kept:.2f}",
            f"AI VIEW {_size(shown.box)}  ssim {score.ai:.2f}",
        ]
        return composer.compose([panel, kept_panel, ai_panel], headers), score

    scores: list[Score] = []
    with impl.Writer(replay_dir / out.VIDEO, composer.size, source.picture().avg_fps) as writer:
        for frame, panel in original.frames(panels):
            image, score = render(frame, panel)
            writer.write(image, frame.ms)
            scores.append(score)
    if not scores:
        raise RuntimeError(f"{source.path} 解不出任何可显示的帧")

    picked = _worst_frames(scores)
    moments: list[out.Moment] = []
    for frame, panel in original.frames(panels):
        if frame.index in picked:
            image, s = render(frame, panel)
            name = f"worst_{len(moments) + 1:02d}_{frame.ms:08d}ms.jpg"
            impl.save(image, replay_dir / name)
            moments.append(
                out.Moment(
                    ms=frame.ms,
                    frame=frame.index,
                    shown=s.shown.id,
                    ssim_kept=s.kept,
                    ssim_ai=s.ai,
                    image=name,
                )
            )

    report = out.Report(
        video=out.VIDEO,
        frame_count=len(scores),
        main_frames=len({s.frame for s in frames.seconds}),
        break_frames=sum(len(s.breaks) for s in frames.seconds),
        sheets=len(sheets.main) + len(sheets.extra),
        tokens=sum(claude_tokens(s.width, s.height) for s in sheets.main)
        + sum(claude_tokens(s.width, s.height) for s in sheets.extra),
        ssim_kept=_stat([s.kept for s in scores]),
        ssim_ai=_stat([s.ai for s in scores]),
        ssim_ai_main_only=_stat([s.main_only for s in scores]),
        worst=moments,
        elapsed_s=round(time.perf_counter() - started, 1),
    )
    contract_io.write(workdir / out.FILE, report)
    log.info("还原完成 frames=%d elapsed=%.1fs", len(scores), report.elapsed_s)
    return report


def _kept_cells(sheets: grid_contract.Sheets) -> dict[int, Kept]:
    """每张保留帧取它第一次出现的格子：AI 看到的就是这一格。"""
    kept: dict[int, Kept] = {}
    pages: list[tuple[bool, grid_contract.MainSheet | grid_contract.ExtraSheet]] = [
        *((True, s) for s in sheets.main),
        *((False, s) for s in sheets.extra),
    ]
    for is_main, sheet in pages:
        for c in sheet.cells:
            if c.frame not in kept:
                box = (c.x, c.y, c.x + c.w, c.y + c.h)
                kept[c.frame] = Kept(c.frame, c.ms, c.id, sheet.file, box, is_main)
    return kept


def _worst_frames(scores: list[Score]) -> set[int]:
    """AI 那栏最差的几刻，彼此隔开至少 1 秒；同一毫秒有两帧时取更差的那帧。"""
    lowest: dict[int, Score] = {}
    for s in scores:
        if s.ms not in lowest or s.ai < lowest[s.ms].ai:
            lowest[s.ms] = s
    moments = worst([(ms, s.ai) for ms, s in lowest.items()], k=WORST_MOMENTS, min_gap_ms=1000)
    return {lowest[ms].index for ms in moments}


def _size(box: tuple[int, int, int, int]) -> str:
    return f"{box[2] - box[0]}x{box[3] - box[1]}"


def _stat(values: list[float]) -> out.Stat:
    ordered = sorted(values)
    return out.Stat(
        mean=round(statistics.fmean(ordered), 4),
        p5=round(ordered[int(len(ordered) * 0.05)], 4),
        min=round(ordered[0], 4),
    )
