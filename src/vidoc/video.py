"""读原视频：取帧、拼图、还原都从这里拿画面。

帧号、时间、转正只有这一套算法，三处说的"第几帧""几秒"才对得上。
"""

from collections.abc import Generator
from dataclasses import dataclass
from pathlib import Path

import av
import numpy as np


@dataclass(frozen=True)
class Frame:
    # 解码顺序的帧号，被裁掉的预滚帧也占号；frames.json、sheets.json 里的帧号就是它
    index: int
    # 相对视频开头的毫秒
    ms: int
    raw: av.VideoFrame


def frames(path: Path, stream_index: int) -> Generator[Frame]:
    """按顺序给出要显示的帧；编辑列表裁掉的预滚帧（时间为负）不给出。"""
    with av.open(str(path)) as container:
        stream = container.streams[stream_index]
        if not isinstance(stream, av.VideoStream):
            raise ValueError(f"流 {stream_index} 不是视频流")
        stream.codec_context.thread_type = "AUTO"
        start = stream.start_time or 0
        for index, frame in enumerate(container.decode(stream)):
            if frame.pts is None:
                raise ValueError(f"第 {index} 帧没有时间戳，无法定位")
            ms = round(float((frame.pts - start) * stream.time_base) * 1000)
            if ms >= 0:
                yield Frame(index, ms, frame)


def upright(
    frame: av.VideoFrame, rotation: int, width: int, height: int, interpolation: str = "AREA"
) -> np.ndarray:
    """缩放到 width × height（转正后的尺寸），按旋转信息转正，返回 RGB 数组。"""
    w, h = (height, width) if rotation % 180 else (width, height)
    arr = frame.reformat(width=w, height=h, format="rgb24", interpolation=interpolation)
    rgb = arr.to_ndarray()
    if rotation == 0:
        return rgb
    return np.ascontiguousarray(np.rot90(rgb, k=rotation // 90), dtype=np.uint8)
