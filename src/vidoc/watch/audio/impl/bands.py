"""从对齐好的音轨算每 10 毫秒的均方功率：全频，和低、中、高三个频段（分界见 core.LOW_HZ、HIGH_HZ）；
再算每格的起音强度：三个频段的分贝各比前一格涨了多少，涨的部分相加（变轻、持平都记 0）。

- 按整分钟分块算，块和视频的分钟一一对应：放大的一段由同样的块拼出，读到的数和每分钟的表逐格相同。
- 每块在频域里分频段再变回时域。补一倍的零再做 FFT，块尾的声音不会绕回块头。
- 频段之间用半个八度的 cos² 过渡，不用直角硬切：硬切在时域上是拖得很长的振铃，会把一下
  响声的能量提前几百毫秒漫到起音之前。三段的振幅加起来正好是原信号。
- 格子落在视频时间轴上：第 k 格是 [10k, 10k+10) 毫秒，音轨第 0 个采样就是 0:00（见 split/sound）。
- 起音要和前一格比：窗口多算前一格（可能在上一分钟的块里），算完丢掉；从 0:00 开始的窗口在前面
  补一格静音，同样处理。所以任何窗口里同一格的起音都一样，放大的一段和每分钟的表对得上。
- 一条音轨记住最近算过的一块：逐分钟往后算时，前一格所在的上一分钟刚算过，不再整块重算。
"""

import wave
from pathlib import Path

import numpy as np

from vidoc.timeline.ids import Span
from vidoc.watch.audio.core import FLOOR_DB, HIGH_HZ, HOP_MS, LOW_HZ, MINUTE_MS, Levels

NAME = (
    f"numpy fft per minute, cos² half-octave crossovers at {LOW_HZ}/{HIGH_HZ} Hz; "
    "rise = summed positive dB steps of the three bands"
)
_FULL_SCALE = 32_768.0


class Track:
    """一条音轨，按整分钟分块算；只记住最近算过的一块。"""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._kept: tuple[int, tuple[np.ndarray, ...]] | None = None

    def minute(self, minute: int) -> tuple[np.ndarray, ...]:
        if self._kept is None or self._kept[0] != minute:
            with wave.open(str(self._path), "rb") as w:
                self._kept = (minute, _minute(w, minute))
        return self._kept[1]


def measure(track: Track, window: Span) -> Levels:
    """window 的起点要落在 10 毫秒的格子上（每分钟的、放大对齐后的都是）。"""
    if window.start_ms % HOP_MS:
        raise ValueError(f"{window}：要分析的一段没有从 10 毫秒的格子开始")
    lead = window.start_ms > 0  # 多算前一格，只拿来比起音
    start = window.start_ms - HOP_MS if lead else 0
    first, last = start // MINUTE_MS, (window.end_ms - 1) // MINUTE_MS
    chunks = [track.minute(m) for m in range(first, last + 1)]
    a = (start - first * MINUTE_MS) // HOP_MS
    b = -(-(window.end_ms - first * MINUTE_MS) // HOP_MS)
    full, low, mid, high = (np.concatenate(band)[a:b] for band in zip(*chunks, strict=True))
    if not lead:  # 0:00 之前当作静音：补一格零功率，和多算的前一格一样只拿来比
        full, low, mid, high = (np.concatenate(([0.0], x)) for x in (full, low, mid, high))
    rise = _rise(np.stack((low, mid, high)))
    return Levels(
        window.start_ms,
        full[1:].tolist(),
        low[1:].tolist(),
        mid[1:].tolist(),
        high[1:].tolist(),
        rise.tolist(),
    )


def _rise(bands: np.ndarray) -> np.ndarray:
    """每格三个频段（bands 的三行）的分贝比前一格涨了多少，涨的部分相加；第一格只拿来比，不出结果。
    分贝的底和表一样是 -90。"""
    db = 10 * np.log10(np.maximum(bands, 10 ** (FLOOR_DB / 10)))
    rise: np.ndarray = np.maximum(np.diff(db, axis=1), 0).sum(axis=0)
    return rise


def _minute(w: wave.Wave_read, minute: int) -> tuple[np.ndarray, ...]:
    """第 minute 分钟（截到音轨末尾）每 10 毫秒一格的全频和三个频段的均方功率。"""
    rate, total = w.getframerate(), w.getnframes()
    start_ms = minute * MINUTE_MS
    end_ms = min(start_ms + MINUTE_MS, -(-total * 1000 // rate))
    cells = -(-(end_ms - start_ms) // HOP_MS)
    edges = np.round((start_ms + HOP_MS * np.arange(cells + 1)) * rate / 1000).astype(np.int64)
    edges = np.clip(edges, 0, total)
    w.setpos(int(edges[0]))
    raw = np.frombuffer(w.readframes(int(edges[-1] - edges[0])), dtype="<i2")
    x = raw.astype(np.float64) / _FULL_SCALE
    n = 2 * x.size
    spectrum = np.fft.rfft(x, n=n)
    freqs = np.fft.rfftfreq(n, 1 / rate)
    below_low, below_high = _below(freqs, LOW_HZ), _below(freqs, HIGH_HZ)
    gains = (below_low, below_high - below_low, 1 - below_high)
    bands = [np.fft.irfft(spectrum * g, n=n)[: x.size] for g in gains]
    local = edges - edges[0]
    return tuple(_power(s, local) for s in (x, *bands))


def _below(freqs: np.ndarray, edge: float) -> np.ndarray:
    """edge 以下取 1、以上取 0；以 edge 为中心的半个八度里按 cos² 过渡。"""
    octaves = np.log2(np.maximum(freqs, edge / 4) / edge)
    t = np.clip(2 * octaves + 0.5, 0.0, 1.0)
    gain: np.ndarray = np.cos(t * np.pi / 2) ** 2
    return gain


def _power(signal: np.ndarray, edges: np.ndarray) -> np.ndarray:
    """每两个相邻边界之间的均方；没有采样的格子（音轨末尾之后）记 0。"""
    sums = np.concatenate(([0.0], np.cumsum(signal * signal)))
    lengths = np.diff(edges)
    energy = sums[edges[1:]] - sums[edges[:-1]]
    power: np.ndarray = np.divide(energy, lengths, out=np.zeros(len(lengths)), where=lengths > 0)
    return power
