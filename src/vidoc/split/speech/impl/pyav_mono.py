"""识别用的音频：声音这一步导出的音轨（第 0 个采样就是画面的 0:00），用 PyAV 解成单声道浮点，只留
要听的一段。采样率由引擎定。"""

import itertools
from pathlib import Path

import av
import numpy as np

from vidoc.timeline.ids import Span


def load(track: Path, heard: Span, rate: int | None = None) -> tuple[np.ndarray, int]:
    """音轨上 heard 这一段，单声道 float32，和它的采样率；rate 为空就按音轨原样，不重采样。
    第 0 个采样是这一段的开头。从头解、逐块重采样（和整条解完再截出来的逐字节相同），只留这一段的
    采样，解到段尾就停：52 分钟的课只听 10 秒，不必把整条音轨放进内存。"""
    with av.open(str(track)) as container:
        rate = rate or container.streams.audio[0].codec_context.sample_rate
        start, end = heard.start_ms * rate // 1000, heard.end_ms * rate // 1000
        resampler = av.AudioResampler(format="flt", layout="mono", rate=rate)
        kept: list[np.ndarray] = []
        done = 0  # 已经解出的采样数
        # 最后的 None 让重采样器交出还压着的采样
        for frame in itertools.chain(container.decode(audio=0), [None]):
            for out in resampler.resample(frame):
                chunk = out.to_ndarray().reshape(-1)
                kept.append(chunk[max(start - done, 0) : max(end - done, 0)])
                done += chunk.size
            if done >= end:
                break
    if not kept:
        return np.zeros(0, dtype=np.float32), rate
    return np.concatenate(kept).astype(np.float32, copy=False), rate
