"""拼图这一步的外壳：按 frames.json 选好的帧，从原视频取画面，拼出主线图和补充图。

主线图和补充图都是缩略图，只负责让 AI 看懂主线和大致轮廓，不追求看清细节。
先排版（每张图放哪些格、放在哪），再把原视频解一遍：一张图要的帧到齐就画，画完就放掉，
内存里只留还没画完的几张图要的缩略图。
"""

import logging
import math
import shutil
import time
from collections import Counter
from contextlib import closing
from dataclasses import dataclass
from itertools import groupby
from pathlib import Path

import numpy as np

from vidoc import contract_io, video
from vidoc.split.frames import contract as frames_contract
from vidoc.split.probe import contract as probe_contract
from vidoc.timeline.ids import timestamp
from vidoc.watch.grid import contract as out
from vidoc.watch.grid.core import Layout, Limits, fit, paginate, positions, tokens
from vidoc.watch.grid.impl import pillow_sheet

log = logging.getLogger(__name__)

# Claude 读图的上限：长边超过 1568 或面积超过约 115 万像素的图会被缩小
LIMITS = Limits(max_edge=1568, max_pixels=1_150_000)
SECONDS_PER_MINUTE = 60
# 一格画面的宽度：竖屏一分钟约 6000 token，标题、按钮这类大字看得清
CELL_W = 200
# 缩小用 Lanczos：同样大小下字的边缘更清楚
_RESAMPLE = "LANCZOS"

# 一格：编号、帧号、时间戳、标签各行
_Entry = tuple[str, int, int, tuple[str, ...]]
# 一张缩略图：帧号、宽、高
_Thumb = tuple[int, int, int]


@dataclass(frozen=True)
class _Planned:
    """一张图的排版，sheet 是写进契约的样子，labels 与 sheet.cells 一一对应。"""

    sheet: out.MainSheet | out.ExtraSheet
    layout: Layout
    labels: list[tuple[str, ...]]

    @property
    def last_frame(self) -> int:
        """这一帧解出来，这张图要的帧就到齐了。"""
        return max(c.frame for c in self.sheet.cells)


def run(workdir: Path) -> out.Sheets:
    source = contract_io.read(workdir / probe_contract.FILE, probe_contract.Source)
    frames = contract_io.read(workdir / frames_contract.FILE, frames_contract.Frames)
    started = time.perf_counter()
    planned = _plan(frames)
    for name in (out.MAIN_DIR, out.EXTRA_DIR):
        if (workdir / name).exists():
            shutil.rmtree(workdir / name)  # 上次的图和这次可能不同，整目录重建
    _draw(source, planned, workdir)

    mains = [p.sheet for p in planned if isinstance(p.sheet, out.MainSheet)]
    extras = [p.sheet for p in planned if isinstance(p.sheet, out.ExtraSheet)]
    result = out.Sheets(
        max_edge=LIMITS.max_edge,
        max_pixels=LIMITS.max_pixels,
        main=mains,
        extra=extras,
        tokens=sum(p.sheet.tokens for p in planned),
    )
    contract_io.write(workdir / out.FILE, result)
    log.info(
        "拼图完成 main=%d extra=%d tokens=%d elapsed=%.1fs",
        len(mains), len(extras), result.tokens, time.perf_counter() - started,
    )  # fmt: skip
    return result


def _plan(frames: frames_contract.Frames) -> list[_Planned]:
    aspect = frames.height / frames.width
    # 主线图每格一行标签"0:05 +3"；补充图每格两行：编号和精确时间
    main_label_h = pillow_sheet.label_height(1)
    extra_label_h = pillow_sheet.label_height(2)
    planned: list[_Planned] = []
    for minute, group in groupby(frames.seconds, key=lambda s: s.second // SECONDS_PER_MINUTE):
        seconds = list(group)
        per, full = paginate(len(seconds), aspect, LIMITS, CELL_W, main_label_h)
        for page, start in enumerate(range(0, len(seconds), per), start=1):
            chunk = seconds[start : start + per]
            rows = math.ceil(len(chunk) / full.cols)
            layout = Layout(full.cols, rows, full.cell_w, full.cell_h, full.label_h)
            entries: list[_Entry] = [
                (s.id, s.frame, s.ms, (f"{s.id} +{len(s.breaks)}" if s.breaks else s.id,))
                for s in chunk
            ]
            sheet = out.MainSheet(
                file=out.main_file(minute, page), minute=minute, page=page,
                width=layout.width, height=layout.height,
                tokens=tokens(layout.width, layout.height), cells=_cells(layout, entries),
            )  # fmt: skip
            planned.append(_Planned(sheet, layout, [e[3] for e in entries]))
        for s in seconds:
            if not s.breaks:
                continue
            layout = fit(len(s.breaks), aspect, LIMITS, full.cell_w, extra_label_h)
            entries = [(b.id, b.frame, b.ms, (b.id, timestamp(b.ms))) for b in s.breaks]
            extra = out.ExtraSheet(
                file=out.extra_file(s.second), minute=minute, second=s.id,
                width=layout.width, height=layout.height,
                tokens=tokens(layout.width, layout.height), cells=_cells(layout, entries),
            )  # fmt: skip
            planned.append(_Planned(extra, layout, [e[3] for e in entries]))
    return planned


def _cells(layout: Layout, entries: list[_Entry]) -> list[out.Cell]:
    origins = positions(layout, len(entries))
    return [
        out.Cell(
            id=cid, frame=frame, ms=ms, x=x, y=y + layout.label_h, w=layout.cell_w, h=layout.image_h
        )
        for (cid, frame, ms, _), (x, y) in zip(entries, origins, strict=True)
    ]


def _draw(source: probe_contract.Source, planned: list[_Planned], workdir: Path) -> None:
    # 同一帧可能出现在多格里（可变帧率时几秒共用一帧），按用到的次数决定何时放掉
    wanted: dict[int, set[tuple[int, int]]] = {}
    uses: Counter[_Thumb] = Counter()
    for p in planned:
        for c in p.sheet.cells:
            wanted.setdefault(c.frame, set()).add((c.w, c.h))
            uses[(c.frame, c.w, c.h)] += 1
    queue = sorted(planned, key=lambda p: p.last_frame)
    thumbs: dict[_Thumb, np.ndarray] = {}
    drawn = 0
    rotation = source.video.rotation
    with closing(video.frames(Path(source.path), source.video.index)) as decoded:
        for frame in decoded:
            for w, h in wanted.get(frame.index, ()):
                thumbs[(frame.index, w, h)] = video.upright(frame.raw, rotation, w, h, _RESAMPLE)
            while drawn < len(queue) and queue[drawn].last_frame <= frame.index:
                _render(queue[drawn], thumbs, workdir)
                for c in queue[drawn].sheet.cells:
                    key = (c.frame, c.w, c.h)
                    uses[key] -= 1
                    if uses[key] == 0:
                        del thumbs[key]
                drawn += 1
            if drawn == len(queue):
                break  # 要的帧都齐了，后面不用再解
    if drawn < len(queue):
        missing = queue[drawn]
        raise RuntimeError(
            f"原视频里找不到 {missing.sheet.file} 要的第 {missing.last_frame} 帧："
            "frames.json 和原视频对不上，删掉作业目录重跑"
        )


def _render(p: _Planned, thumbs: dict[_Thumb, np.ndarray], workdir: Path) -> None:
    pillow_sheet.render(
        p.layout.width,
        p.layout.height,
        p.layout.cell_w,
        p.layout.label_h,
        [
            pillow_sheet.Placed(thumbs[(c.frame, c.w, c.h)], c.x, c.y - p.layout.label_h, labels)
            for c, labels in zip(p.sheet.cells, p.labels, strict=True)
        ],
        workdir / p.sheet.file,
    )
