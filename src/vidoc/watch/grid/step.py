"""拼图这一步的外壳：读 frames.json，按分钟出主图、按秒出补充图，写 sheets.json。"""

import logging
import math
import shutil
import time
from collections.abc import Sequence
from itertools import groupby
from pathlib import Path

from vidoc import contract_io
from vidoc.split.frames import contract as frames_contract
from vidoc.timeline.ids import timestamp
from vidoc.watch.grid import contract as out
from vidoc.watch.grid.core import Layout, Limits, fit, positions, tokens
from vidoc.watch.grid.impl import pillow_sheet

# 一格：编号、帧号、时间戳、标签各行
Entry = tuple[str, int, int, tuple[str, ...]]

log = logging.getLogger(__name__)

# Claude 读图的上限：长边超过 1568 或面积超过约 115 万像素的图会被缩小
LIMITS = Limits(max_edge=1568, max_pixels=1_150_000)
SECONDS_PER_SHEET = 60


def run(workdir: Path) -> out.Sheets:
    frames = contract_io.read(workdir / frames_contract.FILE, frames_contract.Frames)
    source_dir = workdir / frames_contract.IMAGE_DIR
    sheet_dir = workdir / out.IMAGE_DIR
    if sheet_dir.exists():
        shutil.rmtree(sheet_dir)
    sheet_dir.mkdir()

    started = time.perf_counter()
    aspect = frames.height / frames.width
    # 主图每格一行标签"0:05 +3"；补充图每格两行：编号和精确时间
    main = fit(SECONDS_PER_SHEET, aspect, LIMITS, label_h=pillow_sheet.label_height(1))
    second_label_h = pillow_sheet.label_height(2)
    sheets: list[out.Sheet] = []
    cells: list[Entry]
    for minute, group in groupby(frames.seconds, key=lambda s: s.second // SECONDS_PER_SHEET):
        seconds = list(group)
        rows = math.ceil(len(seconds) / main.cols)
        layout = Layout(main.cols, rows, main.cell_w, main.cell_h, main.label_h)
        cells = [
            (s.id, s.frame, s.ms, (f"{s.id} +{len(s.breaks)}" if s.breaks else s.id,))
            for s in seconds
        ]
        sheets.append(
            _draw("minute", minute, out.minute_file(minute), layout, cells, source_dir, sheet_dir)
        )
        for s in seconds:
            if not s.breaks:
                continue
            layout = fit(
                len(s.breaks), aspect, LIMITS, max_cell_w=main.cell_w, label_h=second_label_h
            )
            cells = [(b.id, b.frame, b.ms, (b.id, timestamp(b.ms))) for b in s.breaks]
            sheets.append(
                _draw(
                    "second",
                    s.second,
                    out.second_file(s.second),
                    layout,
                    cells,
                    source_dir,
                    sheet_dir,
                )
            )

    result = out.Sheets(
        max_edge=LIMITS.max_edge,
        max_pixels=LIMITS.max_pixels,
        sheets=sheets,
        tokens=sum(s.tokens for s in sheets),
    )
    contract_io.write(workdir / out.FILE, result)
    minute_sheets = sum(s.kind == "minute" for s in sheets)
    log.info(
        "拼图完成 sheets=%d minute=%d second=%d tokens=%d elapsed=%.1fs",
        len(sheets), minute_sheets, len(sheets) - minute_sheets, result.tokens,
        time.perf_counter() - started,
    )  # fmt: skip
    return result


def _draw(
    kind: str,
    index: int,
    file: str,
    layout: Layout,
    cells: Sequence[Entry],
    source_dir: Path,
    sheet_dir: Path,
) -> out.Sheet:
    pos = positions(layout, len(cells))
    pillow_sheet.render(
        layout.width,
        layout.height,
        layout.cell_w,
        layout.image_h,
        layout.label_h,
        [
            pillow_sheet.Placed(source_dir / frames_contract.image_name(frame), x, y, labels)
            for (_, frame, _, labels), (x, y) in zip(cells, pos, strict=True)
        ],
        sheet_dir / file,
    )
    return out.Sheet(
        kind="minute" if kind == "minute" else "second",
        index=index,
        file=file,
        width=layout.width,
        height=layout.height,
        tokens=tokens(layout.width, layout.height),
        cells=[
            out.Cell(
                id=cid,
                frame=frame,
                ms=ms,
                x=x,
                y=y + layout.label_h,
                w=layout.cell_w,
                h=layout.image_h,
            )
            for (cid, frame, ms, _), (x, y) in zip(cells, pos, strict=True)
        ],
    )
