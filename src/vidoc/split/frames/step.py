"""取帧这一步的外壳：读 source.json，逐帧量新增信息，决定留哪些帧，写 frames.json；
逐帧的新增信息另存 info.json。

只做决定，不存图：画面由用到的步骤按帧号从原视频取。
"""

import logging
import time
from pathlib import Path

from vidoc import contract_io, video
from vidoc.split.frames import contract as out
from vidoc.split.frames.core import FrameInfo, Selector
from vidoc.split.frames.impl import pyav_x264 as impl
from vidoc.split.probe import contract as probe

log = logging.getLogger(__name__)


def run(workdir: Path, budget: int) -> out.Frames:
    source = contract_io.read(workdir / probe.FILE, probe.Source)
    picture = source.picture()
    rotation = picture.rotation
    width, height = picture.width, picture.height
    if rotation % 180:
        width, height = height, width
    aw, ah = impl.analysis_size(width, height)

    meter = impl.InfoMeter(aw, ah)
    selector = Selector(budget)
    curve = out.Info(meter=impl.NAME, ms=[], info=[])
    started = time.perf_counter()
    for frame in video.frames(Path(source.path), picture.index):
        info = meter.measure(video.upright(frame.raw, rotation, aw, ah))
        selector.feed(FrameInfo(frame.index, frame.ms, info))
        curve.ms.append(frame.ms)
        curve.info.append(info)
    count = len(curve.ms)
    if count == 0:
        raise RuntimeError(f"{source.path} 解不出任何可显示的帧")
    plans = selector.finish()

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
    # frames.json 是这一步做完的标志，最后写：中途断了，下次连同 info.json 一起重来
    contract_io.write(workdir / out.INFO_FILE, curve)
    contract_io.write(workdir / out.FILE, result)
    breaks = sum(len(s.breaks) for s in result.seconds)
    log.info(
        "取帧完成 frames=%d seconds=%d breaks=%d budget=%d elapsed=%.1fs",
        count, len(result.seconds), breaks, budget, time.perf_counter() - started,
    )  # fmt: skip
    return result
