"""取帧这一步的外壳：按"取什么"从原视频取出画面，存进这个视频的 detail/。

单帧存原尺寸、按旋转信息转正，不为某个模型预先缩小。一段时间先数出有几帧，
再取出要放的几帧拼成一张；--sheet 把这次的单帧按写的顺序拼成一张。只取一块时先转正、再裁、再缩。
文件名由取到的画面决定：
同样的请求再取一次是覆盖同一个文件，不会越存越多；它和主线图、补充图一样是缓存，删了再取就回来了。
"""

import hashlib
import logging
from collections.abc import Callable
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
from vidoc.timeline.ids import Span, timestamp
from vidoc.watch.detail.core import (
    MAX_CELLS,
    Box,
    Crop,
    Kept,
    Spec,
    name,
    pixels,
    resolve,
    sample,
)

log = logging.getLogger(__name__)

DIR = "detail"


@dataclass(frozen=True)
class Taken:
    """取出的一张图。"""

    file: Path
    # 对应命令里的第几个写法：单帧、一段时间各一个；--sheet 拼成的一张是这次全部的单帧
    specs: tuple[int, ...]
    # 图上每一格的时间（毫秒），按图上的顺序；原尺寸的单帧就一格
    shown: tuple[int, ...]
    # 一段时间里一共几帧（多于格数就是均匀取的）；其余的等于格数
    total: int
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


def run(
    workdir: Path, path: Path, specs: list[Spec], crop: Crop | None, sheet: bool
) -> list[Taken]:
    """path：原视频，用调用者给的路径（视频挪过位置，source.json 里记的就旧了）。
    crop：只取画面的这一块，作用于全部写法。sheet：单帧拼成一张，放在最后。"""
    source = contract_io.read(workdir / probe_contract.FILE, probe_contract.Source)
    frames = contract_io.read(workdir / frames_contract.FILE, frames_contract.Frames)
    kept = {s.second: Kept(s.ms, tuple(b.ms for b in s.breaks)) for s in frames.seconds}
    # 全部核对完再动手：有一个不对，就一个都不取
    targets = [resolve(spec, kept, source.duration_ms) for spec in specs]
    picture = source.picture()
    v = _Video(path, picture.index, picture.rotation, frames.width, frames.height)
    box = pixels(crop, v.width, v.height) if crop else None
    out_dir = workdir / DIR
    taken: list[Taken] = []
    singles: list[tuple[int, int]] = []  # 拼成一张的单帧：第几个写法、哪一刻
    for i, target in enumerate(targets):
        if isinstance(target, Span):
            taken.append(_span(v, i, target, box, out_dir))
        elif sheet:
            singles.append((i, target.ms))
        else:
            taken.append(_instant(v, i, target.ms, box, out_dir))
    if singles:
        taken.append(_sheet(v, [(i, name(specs[i]), ms) for i, ms in singles], box, out_dir))
    log.info("取帧完成 %d 张", len(taken))
    return taken


def _instant(v: _Video, index: int, ms: int, box: Box | None, out_dir: Path) -> Taken:
    shown, image = _at(v, ms, lambda raw: video.upright(raw, v.rotation, v.width, v.height))
    out = out_dir / f"t{shown:08d}{_suffix(box)}.jpg"
    draw.save(_cut(image, box) if box else image, out)
    return Taken(out, (index,), (shown,), 1, box)


def _span(v: _Video, index: int, span: Span, box: Box | None, out_dir: Path) -> Taken:
    # 第一遍只解码、数出这段时间里有哪些帧，第二遍只把要放的帧缩成格子：
    # 不必把整段的原尺寸画面都留在内存里
    with closing(video.frames_from(v.path, v.stream, span.start_ms)) as shown:
        first = next(shown, None)
        if first is None:
            raise RuntimeError(f"原视频里取不到 {timestamp(span.start_ms)} 的画面：{v.path}")
        times = [first.ms, *(f.ms for f in takewhile(lambda f: f.ms < span.end_ms, shown))]
    chosen = [times[i] for i in sample(len(times), MAX_CELLS)]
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
    return Taken(out, (index,), tuple(chosen), len(times), box)


def _sheet(v: _Video, cells: list[tuple[int, str, int]], box: Box | None, out_dir: Path) -> Taken:
    """几个单帧按写的顺序拼成一张，每格标写法和精确时间；格子不放大到超过原尺寸。

    cells：第几个写法、它写回的文字、哪一刻。
    """
    w, h = box.size if box else (v.width, v.height)
    layout = fit(len(cells), h / w, LIMITS, max_cell_w=w, label_h=draw.label_height(2))
    placed, shown = [], []
    for (_, label, ms), (x, y) in zip(cells, positions(layout, len(cells)), strict=True):
        at, image = _at(v, ms, lambda raw: _thumb(v, raw, box, layout.cell_w, layout.image_h))
        placed.append(draw.Placed(image, x, y, (label, timestamp(at))))
        shown.append(at)
    # 同样一组时刻再取一次是同一个文件：名字由这几帧按顺序的时间决定
    digest = hashlib.sha256(",".join(map(str, shown)).encode()).hexdigest()[:8]
    out = out_dir / f"g{min(shown):08d}-{max(shown):08d}-{digest}{_suffix(box)}.jpg"
    draw.render(layout.width, layout.height, layout.cell_w, layout.label_h, placed, out)
    return Taken(out, tuple(i for i, _, _ in cells), tuple(shown), len(shown), box)


def _at(
    v: _Video, ms: int, convert: Callable[[av.VideoFrame], np.ndarray]
) -> tuple[int, np.ndarray]:
    """ms 那一刻屏幕上的帧：它的时间，和转换好的画面（在解码器关掉之前转）。"""
    with closing(video.frames_from(v.path, v.stream, ms)) as shown:
        frame = next(shown, None)
        if frame is None:
            raise RuntimeError(f"原视频里取不到 {timestamp(ms)} 的画面：{v.path}")
        return frame.ms, convert(frame.raw)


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
