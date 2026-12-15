"""还原的决策：原视频每一刻该显示哪张保留帧，以及还原最差的是哪几刻。"""

import bisect


class Holder[K]:
    """每一刻显示时间不晚于它的最近一张保留帧；还没到第一张时先显示第一张。"""

    def __init__(self, kept: list[tuple[int, K]]) -> None:
        if not kept:
            raise ValueError("没有保留帧，无法还原")
        ordered = sorted(kept, key=lambda item: item[0])
        self._times = [ms for ms, _ in ordered]
        self._keys = [key for _, key in ordered]

    def at(self, ms: int) -> K:
        i = bisect.bisect_right(self._times, ms) - 1
        return self._keys[max(i, 0)]


def worst(scores: list[tuple[int, float]], k: int, min_gap_ms: int) -> list[int]:
    """分数最低的 k 个时刻，彼此至少隔 min_gap_ms，避免全挤在同一处。按时间排序返回。"""
    picked: list[int] = []
    for ms, _ in sorted(scores, key=lambda item: item[1]):
        if len(picked) == k:
            break
        if all(abs(ms - p) >= min_gap_ms for p in picked):
            picked.append(ms)
    return sorted(picked)
