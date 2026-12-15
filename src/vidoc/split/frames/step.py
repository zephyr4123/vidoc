"""取帧这一步的外壳：读 source.json，逐帧解码测信息量，保留帧落盘，写 frames.json。"""

import logging
import shutil
import time
from pathlib import Path

from vidoc import contract_io
from vidoc.split.frames import contract as out
from vidoc.split.frames.core import FrameInfo, Selector
from vidoc.split.frames.impl import pyav_x264 as impl
from vidoc.split.probe import contract as probe

log = logging.getLogger(__name__)


def run(workdir: Path, budget: int) -> out.Frames:
    source = contract_io.read(workdir / probe.FILE, probe.Source)
    rotation = source.video.rotation
    width, height = source.video.width, source.video.height
    if rotation % 180:
        width, height = height, width
    aw, ah = impl.analysis_size(width, height)

    image_dir = workdir / out.IMAGE_DIR
    if image_dir.exists():
        shutil.rmtree(image_dir)  # 上次的保留帧和这次可能不同，整目录重建
    image_dir.mkdir()

    meter = impl.InfoMeter(aw, ah)
    selector = Selector(budget)
    prev: impl.Decoded | None = None
    count = preroll = 0
    started = time.perf_counter()
    for decoded in impl.decode(Path(source.path), source.video.index):
        if decoded.ms < 0:
            preroll += 1  # 编辑列表裁掉的预滚帧，不会显示
            continue
        info = meter.measure(impl.upright(decoded.frame, rotation, aw, ah))
        for index in selector.feed(FrameInfo(decoded.index, decoded.ms, info)):
            frame = decoded if index == decoded.index else prev
            if frame is None or frame.index != index:
                raise RuntimeError(f"要保存的帧 {index} 已不在缓冲里")
            impl.save_jpeg(frame.frame, rotation, image_dir / out.image_name(index))
        prev = decoded
        count += 1
    plans = selector.finish()
    if prev is None:
        raise RuntimeError(f"{source.path} 解不出任何可显示的帧")
    last = image_dir / out.image_name(prev.index)
    if not last.exists():
        impl.save_jpeg(prev.frame, rotation, last)

    result = out.Frames(
        params=out.Params(budget=budget, meter=impl.NAME, analysis_width=aw, analysis_height=ah),
        frame_count=count,
        width=width,
        height=height,
        seconds=[
            out.Second(
                id=p.id, second=p.second, frame=p.frame, ms=p.ms, info=p.info,
                breaks=[out.Break(id=b.id, frame=b.frame, ms=b.ms, info=b.info) for b in p.breaks],
            )
            for p in plans
        ],
    )  # fmt: skip
    contract_io.write(workdir / out.FILE, result)
    breaks = sum(len(s.breaks) for s in result.seconds)
    log.info(
        "取帧完成 frames=%d preroll=%d seconds=%d breaks=%d budget=%d elapsed=%.1fs",
        count, preroll, len(result.seconds), breaks, budget, time.perf_counter() - started,
    )  # fmt: skip
    return result
