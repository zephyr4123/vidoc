"""声音的当前实现：PyAV 解第一条音轨，重采样成 22050 Hz 单声道 16 位，对齐画面的 0:00 写成 WAV。

边解边写，长视频也只占一小块内存。对齐：第一个音频帧的时间减去画面流的起点，就是音轨比画面
晚开始多少；晚开始的在前面补静音，早开始的裁掉开头，结尾补齐或裁到片长。假定音轨中间没有断档。
"""

import os
import wave
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

import av
import numpy as np

NAME = "pyav wav s16 mono"
_SILENCE = 1 << 16  # 一次补多少个静音采样


@dataclass(frozen=True)
class Extracted:
    samples: int
    source_rate: int
    source_channels: int
    offset_ms: int


def extract(video: Path, video_index: int, duration_ms: int, rate: int, dest: Path) -> Extracted:
    """把 video 的第一条音轨写成 dest。先写同目录的临时文件，写完才改名，中断不留半截。"""
    total = round(duration_ms * rate / 1000)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(f"{dest.name}.{os.getpid()}.part")
    try:
        with av.open(str(video)) as container, wave.open(str(tmp), "wb") as out:
            out.setnchannels(1)
            out.setsampwidth(2)
            out.setframerate(rate)
            audio = container.streams.audio[0]
            picture = container.streams[video_index]
            origin = float((picture.start_time or 0) * (picture.time_base or Fraction(0)))
            writer = _Aligned(out, total)
            resampler = av.AudioResampler(format="s16", layout="mono", rate=rate)
            offset_ms = 0
            for frame in container.decode(audio):
                if not writer.started and frame.time is not None:
                    offset_ms = round((frame.time - origin) * 1000)
                    writer.start(round((frame.time - origin) * rate))
                for chunk in resampler.resample(frame):
                    writer.write(chunk.to_ndarray().reshape(-1))
            for chunk in resampler.resample(None):
                writer.write(chunk.to_ndarray().reshape(-1))
            writer.finish()
            codec = audio.codec_context
            extracted = Extracted(total, codec.rate, codec.channels, offset_ms)
        os.replace(tmp, dest)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return extracted


class _Aligned:
    """按画面时间写采样：开头按起点差补静音或跳过，写满片长就停，不够就补静音。"""

    def __init__(self, out: wave.Wave_write, total: int) -> None:
        self._out = out
        self._left = total
        self._skip = 0
        self.started = False

    def start(self, lead: int) -> None:
        self.started = True
        if lead > 0:
            self._silence(lead)
        else:
            self._skip = -lead

    def write(self, samples: np.ndarray) -> None:
        if not self.started:
            self.start(0)
        if self._skip:
            dropped = min(self._skip, samples.size)
            samples, self._skip = samples[dropped:], self._skip - dropped
        samples = samples[: self._left]
        self._out.writeframes(samples.astype("<i2", copy=False).tobytes())
        self._left -= samples.size

    def finish(self) -> None:
        self._silence(self._left)

    def _silence(self, n: int) -> None:
        n = min(n, self._left)
        while n > 0:
            k = min(n, _SILENCE)
            self._out.writeframes(bytes(2 * k))
            self._left -= k
            n -= k
