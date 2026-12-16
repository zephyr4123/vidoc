"""从对齐好的音轨算每 10 毫秒的均方功率：全频，和低（<150 Hz）、中（150–2000 Hz）、高（>2000 Hz）。

三个频段在频域里切开再变回时域，各自按 10 毫秒一格算均方，单位和全频一致，三段加起来约等于全频。
要分析的一段前后各多读 1 秒：频域切开时首尾不会互相串。格子落在视频时间轴上：第 k 格是
[10k, 10k+10) 毫秒，音轨第 0 个采样就是 0:00（见 split/sound）。
"""

import wave
from pathlib import Path

import numpy as np

from vidoc.timeline.ids import Span
from vidoc.watch.audio.core import HOP_MS, Levels

NAME = "numpy fft bands 150/2000 Hz"
LOW_HZ = 150
HIGH_HZ = 2_000
_PAD_MS = 1_000
_FULL_SCALE = 32_768.0


def measure(track: Path, window: Span) -> Levels:
    with wave.open(str(track), "rb") as w:
        rate, total = w.getframerate(), w.getnframes()
        first_ms = window.start_ms - window.start_ms % HOP_MS
        cells = -(-(window.end_ms - first_ms) // HOP_MS)
        edges = np.round((first_ms + HOP_MS * np.arange(cells + 1)) * rate / 1000).astype(np.int64)
        edges = np.clip(edges, 0, total)
        pad = round(_PAD_MS * rate / 1000)
        start, stop = max(0, int(edges[0]) - pad), min(total, int(edges[-1]) + pad)
        w.setpos(start)
        raw = np.frombuffer(w.readframes(stop - start), dtype="<i2")
    x = raw.astype(np.float64) / _FULL_SCALE
    x -= x.mean() if x.size else 0.0  # 直流偏移不是声音
    spectrum = np.fft.rfft(x)
    freqs = np.fft.rfftfreq(x.size, 1 / rate)
    masks = (freqs < LOW_HZ, (freqs >= LOW_HZ) & (freqs < HIGH_HZ), freqs >= HIGH_HZ)
    bands = [np.fft.irfft(spectrum * m, n=x.size) for m in masks]
    local = edges - start
    full, low, mid, high = (_power(s, local) for s in (x, *bands))
    return Levels(first_ms, full, low, mid, high)


def _power(signal: np.ndarray, edges: np.ndarray) -> list[float]:
    """每两个相邻边界之间的均方；没有采样的格子（片尾之后）记 0。"""
    sums = np.concatenate(([0.0], np.cumsum(signal * signal)))
    lengths = np.diff(edges)
    energy = sums[edges[1:]] - sums[edges[:-1]]
    power = np.divide(energy, lengths, out=np.zeros(len(lengths)), where=lengths > 0)
    return [float(p) for p in power]
