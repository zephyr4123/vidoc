"""取帧的当前实现：PyAV 逐帧解码，用 x264 重编码缩略图来测每帧的新增信息量。

编码器先做运动补偿再编码残差：元素挪位置、画面滚动只花几个运动矢量，
真正新出现的内容才花字节。所以固定量化参数下每帧编出来的字节数，
就是一把通用的、自带运动补偿的"新增信息量"尺子。参考帧开到 16，
闪回刚出现过的画面也几乎不花字节，相当于自动去重。
"""

import math
from collections.abc import Iterator
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

import av
import numpy as np

NAME = "x264-cqp28-ref16"
# 分析用缩略图的像素数固定，不同宽高比的视频信息量可比
ANALYSIS_PIXELS = 160 * 288


@dataclass(frozen=True)
class Decoded:
    index: int
    ms: int
    frame: av.VideoFrame


def analysis_size(width: int, height: int) -> tuple[int, int]:
    """按原画宽高比算出缩略图尺寸（偶数，x264 的 yuv420p 要求）。"""
    scale = math.sqrt(ANALYSIS_PIXELS / (width * height))
    return max(2, round(width * scale / 2) * 2), max(2, round(height * scale / 2) * 2)


def decode(path: Path, stream_index: int) -> Iterator[Decoded]:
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
            yield Decoded(index, ms, frame)


def upright(frame: av.VideoFrame, rotation: int, width: int, height: int) -> av.VideoFrame:
    """缩放并按旋转信息转正。width/height 是转正后的目标尺寸。"""
    if rotation % 180 == 0:
        scaled = frame.reformat(width=width, height=height, format="rgb24", interpolation="AREA")
    else:
        scaled = frame.reformat(width=height, height=width, format="rgb24", interpolation="AREA")
    if rotation == 0:
        return scaled
    arr = np.ascontiguousarray(np.rot90(scaled.to_ndarray(), k=rotation // 90), dtype=np.uint8)
    return av.VideoFrame.from_ndarray(arr, format="rgb24")


class InfoMeter:
    """固定量化参数、零延迟的 x264：送进一帧，立即得到这一帧的字节数。"""

    def __init__(self, width: int, height: int) -> None:
        enc = av.CodecContext.create("libx264", "w")
        if not isinstance(enc, av.VideoCodecContext):
            raise TypeError("libx264 不是视频编码器")
        enc.width, enc.height, enc.pix_fmt = width, height, "yuv420p"
        enc.time_base = Fraction(1, 1000)
        enc.options = {
            "qp": "28",
            "tune": "zerolatency",
            "refs": "16",
            # 关掉一切按内容自适应码率的机制，保证字节数只反映新增信息
            "x264-params": "keyint=infinite:scenecut=0:mbtree=0:aq-mode=0:psy=0:merange=32",
        }
        self._enc = enc
        self._n = 0

    def measure(self, frame: av.VideoFrame) -> int:
        yuv = frame.reformat(format="yuv420p")
        yuv.pts = self._n
        self._n += 1
        packets = self._enc.encode(yuv)
        if len(packets) != 1:
            raise RuntimeError(f"零延迟编码器应一进一出，实际吐出 {len(packets)} 个包")
        return packets[0].size


def save_jpeg(frame: av.VideoFrame, rotation: int, path: Path) -> None:
    image = frame.to_image()
    if rotation:
        image = image.rotate(rotation, expand=True)  # Pillow 的正角度是逆时针，和显示矩阵一致
    image.save(path, quality=90)
