"""取帧的当前实现：用 x264 重编码分析缩略图来测每帧的新增信息量。

编码器先做运动补偿再编码残差：元素挪位置、画面滚动只花几个运动矢量，
真正新出现的内容才花字节。所以固定量化参数下每帧编出来的字节数，
就是一把通用的、自带运动补偿的"新增信息量"尺子。参考帧开到 16，
闪回刚出现过的画面也几乎不花字节，相当于自动去重。
"""

import math
from fractions import Fraction

import av
import numpy as np
from av.video.reformatter import ColorRange, VideoReformatter

NAME = "x264-cqp28-ref16"
# 分析用缩略图的像素数固定，不同宽高比的视频信息量可比
ANALYSIS_PIXELS = 160 * 288


def analysis_size(width: int, height: int) -> tuple[int, int]:
    """按原画宽高比算出缩略图尺寸（偶数，x264 的 yuv420p 要求）。"""
    scale = math.sqrt(ANALYSIS_PIXELS / (width * height))
    return max(2, round(width * scale / 2) * 2), max(2, round(height * scale / 2) * 2)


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
        # 转 YUV 的缩放器留着复用：每帧新建会连带新建一组线程，和编码器的线程抢调度
        self._to_yuv = VideoReformatter()

    def measure(self, rgb: np.ndarray) -> int:
        """rgb 是已经转正、缩成分析尺寸的画面。"""
        # 色彩范围写死：RGB 是全范围，编码用标准的有限范围。不跟着原视频的元数据走，
        # 否则同一画面在不同视频里量出来的信息不一样
        yuv = self._to_yuv.reformat(
            av.VideoFrame.from_ndarray(rgb, format="rgb24"),
            format="yuv420p",
            src_color_range=ColorRange.JPEG,
            dst_color_range=ColorRange.MPEG,
        )
        yuv.pts = self._n
        self._n += 1
        packets = self._enc.encode(yuv)
        if len(packets) != 1:
            raise RuntimeError(f"零延迟编码器应一进一出，实际吐出 {len(packets)} 个包")
        return packets[0].size
