"""识别用的音频：声音这一步导出的音轨（第 0 个采样就是画面的 0:00），用 PyAV 换成 16 kHz 单声道
浮点。两个引擎都按这个格式听：whisper 只收 16 kHz，豆包上传前在内存里压成 16 kHz 的 MP3。"""

from pathlib import Path

import av
import numpy as np

SAMPLE_RATE = 16_000


def load(track: Path) -> np.ndarray:
    """对齐好的音轨换成 16 kHz 单声道 float32，第 0 个采样仍是画面的 0:00。"""
    resampler = av.AudioResampler(format="flt", layout="mono", rate=SAMPLE_RATE)
    chunks: list[np.ndarray] = []
    with av.open(str(track)) as container:
        for frame in container.decode(audio=0):
            chunks.extend(out.to_ndarray().reshape(-1) for out in resampler.resample(frame))
    chunks.extend(out.to_ndarray().reshape(-1) for out in resampler.resample(None))
    if not chunks:
        return np.zeros(0, dtype=np.float32)
    return np.concatenate(chunks).astype(np.float32, copy=False)
