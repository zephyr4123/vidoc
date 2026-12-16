"""从起音估节拍的周期候选（numpy）。

1. 在常见拍速范围（60–200 BPM）里对起音做自相关，取最强的几个正的峰：只到整格（10 毫秒），
   150 BPM 附近一格就差约 4 BPM。
2. 每个峰在前后一格里粗找周期（0.01 格）和第一拍（0.1 格），使拍点上的起音平均最强；拍点取
   前后一格里最强的起音，容得下一格的抖动。容了抖动，周期在约 ±0.02 格里得分一样高。
3. 再取每个拍点前后一格里起音最强的那一格，按起音的强弱加权，对"拍序号 → 格"做直线拟合：
   斜率是周期，截距是第一拍。全段几十上百拍一起定，比一格细得多。

只给候选、不替 agent 选：一半、两倍、2/3 这些倍数都会成峰，正确的拍速常常不是最强的那个，
选哪个由 agent 按 audio.md 判断。
"""

from collections.abc import Sequence

import numpy as np

from vidoc.watch.audio.core import HOP_MS, Tempo

LOW_BPM, HIGH_BPM = 60, 200
KEEP = 3
NAME = f"rise autocorrelation {LOW_BPM}-{HIGH_BPM} BPM top {KEEP}, grid search + weighted line fit"
_CELLS_PER_MINUTE = 60_000 // HOP_MS


def candidates(rise: Sequence[float], start_ms: int) -> list[Tempo]:
    """rise：从 start_ms 起每格的起音。返回最多 KEEP 个候选，自相关强的在前；没有起音返回空。"""
    onset = np.asarray(rise, dtype=np.float64)
    x = onset - onset.mean()
    energy = float(x @ x)
    shortest, longest = _CELLS_PER_MINUTE // HIGH_BPM, _CELLS_PER_MINUTE // LOW_BPM
    if energy == 0 or onset.size <= 2 * (longest + 1):
        return []
    lags = np.arange(shortest - 1, longest + 2)
    ac = np.array([x[:-lag] @ x[lag:] for lag in lags]) / energy
    # 负的自相关说明这个周期上不重复，不算候选
    peaks = [i for i in range(1, len(lags) - 1) if ac[i - 1] <= ac[i] >= ac[i + 1] and ac[i] > 0]
    strongest = sorted(peaks, key=lambda i: -ac[i])[:KEEP]
    near = np.maximum(onset, np.maximum(np.roll(onset, 1), np.roll(onset, -1)))
    near[0], near[-1] = max(onset[:2]), max(onset[-2:])  # 首尾不绕回另一头
    found = []
    for i in strongest:
        period, phase = _fit(onset, near, float(lags[i]))
        found.append(
            Tempo(
                bpm=round(_CELLS_PER_MINUTE / period, 2),
                first_ms=start_ms + round(phase * HOP_MS),
                strength=round(float(ac[i]), 2),
            )
        )
    return found


def _fit(onset: np.ndarray, near: np.ndarray, lag: float) -> tuple[float, float]:
    """周期和第一拍（都按格算）：先在 lag 前后一格里粗找，再按拍点做加权直线拟合。"""
    best = (-1.0, lag, 0.0)
    for period in np.arange(lag - 1, lag + 1 + 1e-9, 0.01):
        phases = np.arange(0, period, 0.1)
        beats = np.arange(int(near.size / period) + 1) * period
        at = np.rint(phases[:, None] + beats[None, :]).astype(np.int64)
        inside = at < near.size
        score = np.where(inside, near[np.minimum(at, near.size - 1)], 0).sum(1) / inside.sum(1)
        j = int(np.argmax(score))
        if score[j] > best[0]:
            best = (float(score[j]), float(period), float(phases[j]))
    _, period, phase = best
    n = np.arange(int((onset.size - 1 - phase) / period) + 1)
    around = np.clip(np.rint(phase + n * period).astype(np.int64)[:, None] + [-1, 0, 1], 0,
                     onset.size - 1)  # fmt: skip
    cells = around[np.arange(n.size), np.argmax(onset[around], axis=1)]
    weights = onset[cells]
    if n.size < 2 or not weights.any():
        return period, phase
    # polyfit 的权重乘在残差上（平方前），按起音加权平方残差就传它的平方根
    slope, intercept = np.polyfit(n, cells, 1, w=np.sqrt(weights))
    return float(slope), float(intercept) % float(slope)
