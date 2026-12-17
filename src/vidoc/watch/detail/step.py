"""取帧这一步的外壳：按"取什么"从原视频取出画面，存进这个视频的 detail/。

只要取材（source.json），不必先跑逐秒浏览：单帧存原尺寸、按旋转信息转正，不为某个模型预先缩小。
要取哪几帧，先按每一帧开始显示的时间算好：有逐秒浏览时记下的时间（info.json）就照它，没有就当场
只拆那一段的包（不解码），两者是同一个数。文件名由取到的帧决定（单帧是那一帧的时间，一段时间是
首尾两帧的时间，--sheet 是这几帧按顺序的时间），裁过的带上像素框：写法不同、取到的帧一样，就是
同一个文件；名字和版本都一致就直接返回，不再解码（views）。要画的才经 video.shown_at 跳着解，
解出的帧和算好的时间核对。只取一块时先转正、再裁、再缩。主线格（0:05）是这一秒的最后一帧，不必先
逐秒浏览，和浏览后主线图上那一格是同一帧、同一个文件；补充格（0:05-2）的断点是逐秒浏览量出来的，
跑过它（有 frames.json）才认。取出的图和主线图、补充图一样是缓存，删了再取就回来了。
"""

import hashlib
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import av
import numpy as np

from vidoc import contract_io, video
from vidoc.contract_io import ContractError
from vidoc.sheet import draw
from vidoc.sheet.layout import LIMITS, fit, positions
from vidoc.split.frames import contract as frames_contract
from vidoc.split.probe import contract as probe_contract
from vidoc.timeline.ids import Span, timestamp
from vidoc.views import Views
from vidoc.watch.detail.contract import DIR
from vidoc.watch.detail.core import (
    MAX_CELLS,
    Box,
    Cell,
    Crop,
    Spec,
    SpecError,
    name,
    no_breaks,
    pixels,
    resolve,
    sample,
    shown_frame,
    span_frames,
)

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Taken:
    """取出的一张图，命令按它打印。"""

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


@dataclass(frozen=True)
class _Plan:
    """一张要取的图：取到哪几帧、文件名，画之前就算好。"""

    kind: Literal["instant", "span", "sheet"]
    taken: Taken
    # 每一格标的写法（--sheet 才有）
    labels: tuple[str, ...] = ()


def run(
    workdir: Path,
    path: Path,
    specs: list[Spec],
    crop: Crop | None,
    sheet: bool,
    views: Views,
) -> list[Taken]:
    """path：原视频，用调用者给的路径（视频挪过位置，source.json 里记的就旧了）。
    crop：只取画面的这一块，作用于全部写法。sheet：单帧拼成一张，放在最后。"""
    source = contract_io.read(workdir / probe_contract.FILE, probe_contract.Source)
    # 全部核对完再动手：有一个不对，就一个都不取
    cells = [s for s in specs if isinstance(s, Cell) and s.n]
    breaks = _breaks(workdir, cells[0]) if cells else None
    targets = [resolve(spec, breaks, source.duration_ms) for spec in specs]
    picture = source.picture()
    v = _Video(path, picture.index, picture.rotation, *picture.upright)
    box = pixels(crop, v.width, v.height) if crop else None
    times = _Times(v, _recorded(workdir))
    plans: list[_Plan] = []
    singles: list[tuple[int, int]] = []  # 拼成一张的单帧：第几个写法、哪一帧
    for i, target in enumerate(targets):
        if isinstance(target, Span):
            plans.append(_span_plan(workdir, i, target, times.within(target), box))
        elif sheet:
            singles.append((i, times.at(target.ms)))
        else:
            shown = times.at(target.ms)
            out = workdir / DIR / f"t{shown:08d}{_suffix(box)}.jpg"
            plans.append(_Plan("instant", Taken(out, (i,), (shown,), 1, box)))
    if singles:
        plans.append(_sheet_plan(workdir, [(i, name(specs[i]), ms) for i, ms in singles], box))
    drawn = 0
    for plan in plans:
        relative = str(plan.taken.file.relative_to(workdir))
        if views.current(relative):
            continue
        views.redraw(relative)
        plan.taken.file.parent.mkdir(exist_ok=True)
        _DRAW[plan.kind](v, plan)
        views.done(relative)
        drawn += 1
    log.info("取帧完成 %d 张，新画 %d 张", len(plans), drawn)
    return [plan.taken for plan in plans]


class _Times:
    """每一帧开始显示的时间：逐秒浏览记下的（全片）有就用，没有就当场拆要的那一段的包。"""

    def __init__(self, v: _Video, recorded: list[int] | None) -> None:
        self._v, self._recorded = v, recorded

    def within(self, span: Span) -> list[int]:
        """这段时间里有哪些帧。"""
        return span_frames(self._frames(span.start_ms, span.end_ms), span)

    def at(self, ms: int) -> int:
        """ms 那一刻屏幕上的那一帧。"""
        return shown_frame(self._frames(ms, ms), ms)

    def _frames(self, start_ms: int, end_ms: int) -> list[int]:
        if self._recorded is not None:
            return self._recorded
        return video.frame_times(self._v.path, self._v.stream, start_ms, end_ms)


def _breaks(workdir: Path, first: Cell) -> dict[int, tuple[int, ...]] | None:
    """逐秒浏览量出的每一秒的断点：补充格换成时间要它。没跑过逐秒浏览为空。留下的记录是旧版 vidoc
    的格式、读不了，就停下（退出码 2），和地图、info 说同一件事：再跑逐秒浏览按新版重写；不叫人
    删掉整个视频的产物（那会连付过费的转写一起删）。first：这次写的第一个补充格，写进提示。"""
    path = workdir / frames_contract.FILE
    if not path.exists():
        return None
    try:
        frames = contract_io.read(path, frames_contract.Frames)
    except ContractError as e:
        log.info("%s 读不了，补充格无从换算：%s", path, e)
        why = "这个视频留下的记录是旧版 vidoc 的格式，读不了；vidoc browse 再跑一次时按新版重写"
        raise SpecError(f"{name(first)}：{no_breaks(first.second, why)}") from e
    return {s.second: tuple(b.ms for b in s.breaks) for s in frames.seconds}


def _recorded(workdir: Path) -> list[int] | None:
    """逐秒浏览时逐帧记下的显示时间；没跑过为空，一段时间里有哪些帧就当场拆包。它只是省下拆包的
    记录：旧版 vidoc 的格式、读不了，也当场拆包。"""
    path = workdir / frames_contract.INFO_FILE
    if not path.exists():
        return None
    try:
        return contract_io.read(path, frames_contract.Info).ms
    except ContractError as e:
        log.info("%s 读不了，当场拆包：%s", path, e)
        return None


def _span_plan(workdir: Path, index: int, span: Span, times: list[int], box: Box | None) -> _Plan:
    """times：这段时间里每一帧开始显示的时间，放其中均匀取的几帧。一段时间里的帧是连着的，取哪几帧
    只由首尾两帧定，名字就用这两帧的时间。"""
    if not times:
        raise RuntimeError(f"原视频里没有 {timestamp(span.start_ms)} 起的帧")
    chosen = tuple(times[i] for i in sample(len(times), MAX_CELLS))
    file = workdir / DIR / f"r{times[0]:08d}-{times[-1]:08d}{_suffix(box)}.jpg"
    return _Plan("span", Taken(file, (index,), chosen, len(times), box))


def _sheet_plan(workdir: Path, cells: list[tuple[int, str, int]], box: Box | None) -> _Plan:
    """cells：第几个写法、它写回的文字、哪一帧。名字由这几格按顺序的写法和时间决定：格子上标着写法，
    帧一样、写法不同（如重新浏览后编号变了）就是另一张图。"""
    shown = tuple(ms for _, _, ms in cells)
    marks = ",".join(f"{label}@{ms}" for _, label, ms in cells)
    digest = hashlib.sha256(marks.encode()).hexdigest()[:8]
    file = workdir / DIR / f"g{min(shown):08d}-{max(shown):08d}-{digest}{_suffix(box)}.jpg"
    taken = Taken(file, tuple(i for i, _, _ in cells), shown, len(shown), box)
    return _Plan("sheet", taken, tuple(label for _, label, _ in cells))


def _draw_instant(v: _Video, plan: _Plan) -> None:
    """原尺寸的一帧。"""
    t = plan.taken
    [(at, image)] = video.shown_at(
        v.path,
        v.stream,
        list(t.shown),
        lambda raw: video.upright(raw, v.rotation, v.width, v.height),
    )
    _check(v, [at], t.shown)
    draw.save(_cut(image, t.box) if t.box else image, t.file)


def _draw_span(v: _Video, plan: _Plan) -> None:
    """一段时间：只解要放的那几帧，缩成格子，每格标精确时间。"""
    t = plan.taken
    w, h = t.box.size if t.box else (v.width, v.height)
    layout = fit(len(t.shown), h / w, LIMITS, label_h=draw.label_height(1))
    cells = video.shown_at(
        v.path,
        v.stream,
        list(t.shown),
        lambda raw: _thumb(v, raw, t.box, layout.cell_w, layout.image_h),
    )
    _check(v, [at for at, _ in cells], t.shown)
    placed = [
        draw.Placed(image, x, y, (timestamp(at),))
        for (at, image), (x, y) in zip(cells, positions(layout, len(cells)), strict=True)
    ]
    draw.render(layout.width, layout.height, layout.cell_w, layout.label_h, placed, t.file)


def _draw_sheet(v: _Video, plan: _Plan) -> None:
    """几个单帧按写的顺序拼成一张，每格标写法和精确时间；格子不放大到超过原尺寸。"""
    t = plan.taken
    w, h = t.box.size if t.box else (v.width, v.height)
    layout = fit(len(t.shown), h / w, LIMITS, max_cell_w=w, label_h=draw.label_height(2))
    images = video.shown_at(
        v.path,
        v.stream,
        list(t.shown),
        lambda raw: _thumb(v, raw, t.box, layout.cell_w, layout.image_h),
    )
    _check(v, [at for at, _ in images], t.shown)
    placed = [
        draw.Placed(image, x, y, (label, timestamp(at)))
        for label, (at, image), (x, y) in zip(
            plan.labels, images, positions(layout, len(images)), strict=True
        )
    ]
    draw.render(layout.width, layout.height, layout.cell_w, layout.label_h, placed, t.file)


_DRAW = {"instant": _draw_instant, "span": _draw_span, "sheet": _draw_sheet}


def _check(v: _Video, decoded: list[int], planned: tuple[int, ...]) -> None:
    """解出的帧就是算好要取的那几帧：算的时候没解码，这里核对。"""
    if tuple(decoded) != planned:
        raise RuntimeError(f"解出的帧和算好的显示时间对不上：{v.path}")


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
