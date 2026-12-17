"""识别用的音频：声音这一步导出的音轨（第 0 个采样就是画面的 0:00），用 PyAV 解成单声道浮点，截出
要听的一段。采样率由引擎定：whisper 只收 16 kHz；豆包听音轨原样的采样率，降到 16 kHz 唱段会整段
转不出来（实测见架构文档第 5 节）。"""

from pathlib import Path

import av
import numpy as np

from vidoc.timeline.ids import Span


def load(track: Path, heard: Span, rate: int | None = None) -> tuple[np.ndarray, int]:
    """音轨上 heard 这一段，单声道 float32，和它的采样率；rate 为空就按音轨原样，不重采样。
    第 0 个采样是这一段的开头。"""
    with av.open(str(track)) as container:
        rate = rate or container.streams.audio[0].codec_context.sample_rate
        resampler = av.AudioResampler(format="flt", layout="mono", rate=rate)
        chunks: list[np.ndarray] = []
        for frame in container.decode(audio=0):
            chunks.extend(out.to_ndarray().reshape(-1) for out in resampler.resample(frame))
    chunks.extend(out.to_ndarray().reshape(-1) for out in resampler.resample(None))
    if not chunks:
        return np.zeros(0, dtype=np.float32), rate
    samples = np.concatenate(chunks).astype(np.float32, copy=False)
    return samples[heard.start_ms * rate // 1000 : heard.end_ms * rate // 1000], rate
