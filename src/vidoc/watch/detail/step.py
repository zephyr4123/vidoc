"""取帧这一步的外壳：按"取什么"从原视频取出画面，存进这个视频的 detail/。

只要取材（source.json），不必先跑逐秒浏览：单帧存原尺寸、按旋转信息转正，不为某个模型预先缩小。
一段时间里有哪些帧，有逐帧浏览时记下的时间（info.json）就照它，没有就当场只拆那一段的包（不解码），
两者是同一个数；取出要放的几帧拼成一张。--sheet 把这次的单帧按写的顺序拼成一张。三种都经
video.shown_at 一起取：时刻散在长片子里也是跳着解。只取一块时先转正、再裁、再缩。格子编号
（0:05、0:05-2）是逐秒浏览的产物，跑过它（有 frames.json）才认。
文件名由取到的画面决定：
同样的请求再取一次是覆盖同一个文件，不会越存越多；它和主线图、补充图一样是缓存，删了再取就回来了。
"""

import hashlib
import logging
from dataclasses import dataclass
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
    Cell,
    Crop,
    Kept,
    Spec,
    name,
    pixels,
    resolve,
    sample,
    span_frames,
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
    # 全部核对完再动手：有一个不对，就一个都不取
    kept = _kept(workdir) if any(isinstance(spec, Cell) for spec in specs) else None
    targets = [resolve(spec, kept, source.duration_ms) for spec in specs]
    picture = source.picture()
    v = _Video(path, picture.index, picture.rotation, *picture.upright)
    box = pixels(crop, v.width, v.height) if crop else None
    out_dir = workdir / DIR
    recorded = _recorded(workdir) if any(isinstance(t, Span) for t in targets) else None
    taken: list[Taken] = []
    singles: list[tuple[int, int]] = []  # 拼成一张的单帧：第几个写法、哪一刻
    for i, target in enumerate(targets):
        if isinstance(target, Span):
            times = (
                recorded
                if recorded is not None
                else video.frame_times(path, v.stream, target.start_ms, target.end_ms)
            )
            taken.append(_span(v, i, target, span_frames(times, target), box, out_dir))
        elif sheet:
            singles.append((i, target.ms))
        else:
            taken.append(_instant(v, i, target.ms, box, out_dir))
    if singles:
        taken.append(_sheet(v, [(i, name(specs[i]), ms) for i, ms in singles], box, out_dir))
    log.info("取帧完成 %d 张", len(taken))
    return taken


def _kept(workdir: Path) -> dict[int, Kept] | None:
    """逐秒浏览留下的帧，按秒：格子编号换成时间要它。没跑过逐秒浏览为空。"""
    path = workdir / frames_contract.FILE
    if not path.exists():
        return None
    frames = contract_io.read(path, frames_contract.Frames)
    return {s.second: Kept(s.ms, tuple(b.ms for b in s.breaks)) for s in frames.seconds}


def _recorded(workdir: Path) -> list[int] | None:
    """逐秒浏览时逐帧记下的显示时间；没跑过为空，一段时间里有哪些帧就当场拆包。"""
    path = workdir / frames_contract.INFO_FILE
    if not path.exists():
        return None
    return contract_io.read(path, frames_contract.Info).ms


def _instant(v: _Video, index: int, ms: int, box: Box | None, out_dir: Path) -> Taken:
    [(shown, image)] = video.shown_at(
        v.path, v.stream, [ms], lambda raw: video.upright(raw, v.rotation, v.width, v.height)
    )
    out = out_dir / f"t{shown:08d}{_suffix(box)}.jpg"
    draw.save(_cut(image, box) if box else image, out)
    return Taken(out, (index,), (shown,), 1, box)


def _span(
    v: _Video, index: int, span: Span, times: list[int], box: Box | None, out_dir: Path
) -> Taken:
    """times：这段时间里每一帧开始显示的时间。只解要放的那几帧，缩成格子。"""
    if not times:
        raise RuntimeError(f"原视频里没有 {timestamp(span.start_ms)} 起的帧：{v.path}")
    chosen = [times[i] for i in sample(len(times), MAX_CELLS)]
    w, h = box.size if box else (v.width, v.height)
    layout = fit(len(chosen), h / w, LIMITS, label_h=draw.label_height(1))
    cells = video.shown_at(
        v.path, v.stream, chosen, lambda raw: _thumb(v, raw, box, layout.cell_w, layout.image_h)
    )
    if [at for at, _ in cells] != chosen:
        raise RuntimeError(f"解出的帧和记下的显示时间对不上：{v.path}")
    out = out_dir / f"r{span.start_ms:08d}-{span.end_ms:08d}{_suffix(box)}.jpg"
    draw.render(
        layout.width,
        layout.height,
        layout.cell_w,
        layout.label_h,
        [
            draw.Placed(image, x, y, (timestamp(at),))
            for (at, image), (x, y) in zip(cells, positions(layout, len(cells)), strict=True)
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
    images = video.shown_at(
        v.path,
        v.stream,
        [ms for _, _, ms in cells],
        lambda raw: _thumb(v, raw, box, layout.cell_w, layout.image_h),
    )
    placed = [
        draw.Placed(image, x, y, (label, timestamp(at)))
        for (_, label, _), (at, image), (x, y) in zip(
            cells, images, positions(layout, len(cells)), strict=True
        )
    ]
    shown = [at for at, _ in images]
    # 同样一组时刻再取一次是同一个文件：名字由这几帧按顺序的时间决定
    digest = hashlib.sha256(",".join(map(str, shown)).encode()).hexdigest()[:8]
    out = out_dir / f"g{min(shown):08d}-{max(shown):08d}-{digest}{_suffix(box)}.jpg"
    draw.render(layout.width, layout.height, layout.cell_w, layout.label_h, placed, out)
    return Taken(out, tuple(i for i, _, _ in cells), tuple(shown), len(shown), box)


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
