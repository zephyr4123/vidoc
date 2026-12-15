"""取帧这一步的外壳：按"取什么"从原视频取出画面，存进这个视频的 detail/。

单帧存原尺寸、按旋转信息转正，不为某个模型预先缩小。一段时间先数出有几帧，
再取出要放的几帧拼成一张。只取一块时先转正、再裁、再缩。文件名由取到的画面决定：
同样的请求再取一次是覆盖同一个文件，不会越存越多；它和主线图、补充图一样是缓存，删了再取就回来了。
"""

import logging
from contextlib import closing
from dataclasses import dataclass
from itertools import takewhile
from pathlib import Path

import av
import numpy as np

from vidoc import contract_io, video
from vidoc.sheet import draw
from vidoc.sheet.layout import LIMITS, fit, positions
from vidoc.split.frames import contract as frames_contract
from vidoc.split.probe import contract as probe_contract
from vidoc.timeline.ids import timestamp
from vidoc.watch.detail.core import (
    MAX_SPAN_FRAMES,
    Box,
    Crop,
    Instant,
    Kept,
    Span,
    Spec,
    pixels,
    resolve,
    sample,
)

log = logging.getLogger(__name__)

DIR = "detail"


@dataclass(frozen=True)
class Taken:
    """取出的一张图。单帧：first_ms 就是这一帧的时间，total 和 shown 都是 1。"""

    file: Path
    first_ms: int
    last_ms: int
    # 这段时间里一共几帧、图上放了几帧
    total: int
    shown: int
    # 只取了一块时，裁的是转正后原画面上的这一块
    box: Box | None


@dataclass(frozen=True)
class _Video:
    path: Path
    stream: int
    rotation: int
    # 转正后的原尺寸
    width: int
    height: int


def run(workdir: Path, path: Path, specs: list[Spec], crop: Crop | None) -> list[Taken]:
    """path：原视频，用调用者给的路径（视频挪过位置，source.json 里记的就旧了）。
    crop：只取画面的这一块，作用于全部写法。"""
    source = contract_io.read(workdir / probe_contract.FILE, probe_contract.Source)
    frames = contract_io.read(workdir / frames_contract.FILE, frames_contract.Frames)
    kept = {s.second: Kept(s.ms, tuple(b.ms for b in s.breaks)) for s in frames.seconds}
    # 全部核对完再动手：有一个不对，就一个都不取
    targets = [resolve(spec, kept, source.duration_ms) for spec in specs]
    v = _Video(path, source.video.index, source.video.rotation, frames.width, frames.height)
    box = pixels(crop, v.width, v.height) if crop else None
    out_dir = workdir / DIR
    taken = [
        _instant(v, w.ms, box, out_dir) if isinstance(w, Instant) else _span(v, w, box, out_dir)
        for w in targets
    ]
    log.info("取帧完成 %d 张", len(taken))
    return taken


def _instant(v: _Video, ms: int, box: Box | None, out_dir: Path) -> Taken:
    with closing(video.frames_from(v.path, v.stream, ms)) as shown:
        frame = next(shown, None)
        if frame is None:
            raise RuntimeError(f"原视频里取不到 {timestamp(ms)} 的画面：{v.path}")
        image = video.upright(frame.raw, v.rotation, v.width, v.height)
    out = out_dir / f"t{frame.ms:08d}{_suffix(box)}.jpg"
    draw.save(_cut(image, box) if box else image, out)
    return Taken(out, frame.ms, frame.ms, 1, 1, box)


def _span(v: _Video, span: Span, box: Box | None, out_dir: Path) -> Taken:
    # 第一遍只解码、数出这段时间里有哪些帧，第二遍只把要放的帧缩成格子：
    # 不必把整段的原尺寸画面都留在内存里
    with closing(video.frames_from(v.path, v.stream, span.start_ms)) as shown:
        first = next(shown, None)
        if first is None:
            raise RuntimeError(f"原视频里取不到 {timestamp(span.start_ms)} 的画面：{v.path}")
        times = [first.ms, *(f.ms for f in takewhile(lambda f: f.ms < span.end_ms, shown))]
    chosen = [times[i] for i in sample(len(times), MAX_SPAN_FRAMES)]
    w, h = box.size if box else (v.width, v.height)
    layout = fit(len(chosen), h / w, LIMITS, label_h=draw.label_height(1))
    wanted = set(chosen)
    thumbs = {}
    with closing(video.frames_from(v.path, v.stream, span.start_ms)) as shown:
        for frame in shown:
            if frame.ms in wanted:
                thumbs[frame.ms] = _thumb(v, frame.raw, box, layout.cell_w, layout.image_h)
            if frame.ms >= chosen[-1]:
                break
    if len(thumbs) < len(chosen):
        raise RuntimeError(f"两遍解码对不上：{len(chosen)} 帧里只取到 {len(thumbs)} 帧：{v.path}")
    out = out_dir / f"r{span.start_ms:08d}-{span.end_ms:08d}{_suffix(box)}.jpg"
    draw.render(
        layout.width,
        layout.height,
        layout.cell_w,
        layout.label_h,
        [
            draw.Placed(thumbs[ms], x, y, (timestamp(ms),))
            for ms, (x, y) in zip(chosen, positions(layout, len(chosen)), strict=True)
        ],
        out,
    )
    return Taken(out, chosen[0], chosen[-1], len(times), len(chosen), box)


def _thumb(v: _Video, raw: av.VideoFrame, box: Box | None, width: int, height: int) -> np.ndarray:
    """一格的画面。只取一块时先按原尺寸转正、裁下来再缩：比例是在转正后的画面上量的。"""
    if box is None:
        return video.upright(raw, v.rotation, width, height, draw.RESAMPLE)
    whole = video.upright(raw, v.rotation, v.width, v.height)
    return video.resize(_cut(whole, box), width, height, draw.RESAMPLE)


def _cut(image: np.ndarray, box: Box) -> np.ndarray:
    return np.ascontiguousarray(image[box.top : box.bottom, box.left : box.right])


def _suffix(box: Box | None) -> str:
    """裁过的文件名带上像素框：不覆盖没裁的那张，不同的框各是一个文件。"""
    return f"_c{box.left}-{box.top}-{box.right}-{box.bottom}" if box else ""
