"""还原这一步的外壳：把 AI 看到的格子按原节奏拼回视频，和原视频逐帧比。"""

import logging
import shutil
import statistics
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import av
import numpy as np
from PIL import Image

from vidoc import contract_io
from vidoc.split.frames import contract as frames_contract
from vidoc.split.probe import contract as probe_contract
from vidoc.watch.grid import contract as grid_contract
from vidoc.watch.replay import contract as out
from vidoc.watch.replay.core import Holder, worst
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
    """当前显示的保留帧对应的两栏；保留帧按时间推进，只缓存当前这张。"""

    def __init__(self, workdir: Path, size: tuple[int, int]) -> None:
        self._frames_dir = workdir / frames_contract.IMAGE_DIR
        self._sheets_dir = workdir / grid_contract.IMAGE_DIR
        self._size = size
        self._cache: dict[tuple[str, int], np.ndarray] = {}

    def kept(self, k: Kept) -> np.ndarray:
        return self._get(
            ("kept", k.frame),
            lambda: impl.load(self._frames_dir / frames_contract.image_name(k.frame)),
        )

    def ai(self, k: Kept) -> np.ndarray:
        return self._get(("ai", k.frame), lambda: impl.load(self._sheets_dir / k.sheet).crop(k.box))

    def _get(self, key: tuple[str, int], make: Callable[[], Image.Image]) -> np.ndarray:
        if key not in self._cache:
            if len(self._cache) > 8:
                self._cache.clear()
            self._cache[key] = impl.image_panel(make(), self._size)
        return self._cache[key]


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
    by_all = Holder([(k.ms, k) for k in kept_all.values()])
    by_main = Holder([(k.ms, k) for k in kept_all.values() if k.main])
    size = impl.panel_size(frames.width, frames.height)
    panels = Panels(workdir, size)
    composer = impl.Composer(size, columns=3)
    rotation = source.video.rotation

    def render(index: int, ms: int, frame: av.VideoFrame) -> tuple[np.ndarray, Score]:
        original = impl.frame_panel(frame, rotation, size)
        shown, main = by_all.at(ms), by_main.at(ms)
        kept_panel, ai_panel = panels.kept(shown), panels.ai(shown)
        score = Score(
            index, ms, shown,
            kept=impl.ssim(original, kept_panel),
            ai=impl.ssim(original, ai_panel),
            main_only=impl.ssim(original, panels.ai(main)),
        )  # fmt: skip
        headers = [
            f"ORIGINAL  {ms / 1000:.3f}s",
            f"KEPT {shown.id} @{shown.ms / 1000:.2f}s  ssim {score.kept:.2f}",
            f"AI VIEW {_size(shown.box)}  ssim {score.ai:.2f}",
        ]
        return composer.compose([original, kept_panel, ai_panel], headers), score

    scores: list[Score] = []
    with impl.Writer(replay_dir / out.VIDEO, composer.size, source.video.avg_fps) as writer:
        for index, ms, frame in impl.decode(Path(source.path), source.video.index):
            image, score = render(index, ms, frame)
            writer.write(image, ms)
            scores.append(score)
    if not scores:
        raise RuntimeError(f"{source.path} 解不出任何可显示的帧")

    picked = set(worst([(s.ms, s.ai) for s in scores], k=WORST_MOMENTS, min_gap_ms=1000))
    moments: list[out.Moment] = []
    for index, ms, frame in impl.decode(Path(source.path), source.video.index):
        if ms in picked:
            image, s = render(index, ms, frame)
            name = f"worst_{len(moments) + 1:02d}_{ms:08d}ms.jpg"
            impl.save(image, replay_dir / name)
            moments.append(
                out.Moment(
                    ms=ms, frame=index, shown=s.shown.id, ssim_kept=s.kept, ssim_ai=s.ai, image=name
                )
            )
            picked.discard(ms)  # 同一毫秒可能有两帧（极高帧率），只取第一帧

    breaks = sum(len(s.breaks) for s in frames.seconds)
    report = out.Report(
        video=out.VIDEO,
        frame_count=len(scores),
        main_frames=len({s.frame for s in frames.seconds}),
        break_frames=breaks,
        sheets=len(sheets.sheets),
        tokens=sheets.tokens,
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
    for sheet in sheets.sheets:
        for c in sheet.cells:
            if c.frame not in kept:
                box = (c.x, c.y, c.x + c.w, c.y + c.h)
                kept[c.frame] = Kept(c.frame, c.ms, c.id, sheet.file, box, sheet.kind == "minute")
    return kept


def _size(box: tuple[int, int, int, int]) -> str:
    return f"{box[2] - box[0]}x{box[3] - box[1]}"


def _stat(values: list[float]) -> out.Stat:
    ordered = sorted(values)
    return out.Stat(
        mean=round(statistics.fmean(ordered), 4),
        p5=round(ordered[int(len(ordered) * 0.05)], 4),
        min=round(ordered[0], 4),
    )
