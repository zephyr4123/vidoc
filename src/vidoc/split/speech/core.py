"""整理识别出的句子：去掉空句，裁进片长，按开始时间排好。

时间已按声音流和画面流的起点差校正过，可能落到片头之前或片尾之后，这里统一收进 [0, 片长]。
"""

from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True)
class Line:
    start_ms: int
    end_ms: int
    text: str


def tidy(lines: Iterable[Line], duration_ms: int) -> list[Line]:
    kept = []
    for line in lines:
        text = line.text.strip()
        if not text or line.start_ms >= duration_ms:
            continue
        start = max(line.start_ms, 0)
        end = min(max(line.end_ms, start), duration_ms)
        kept.append(Line(start, end, text))
    return sorted(kept, key=lambda line: (line.start_ms, line.end_ms))
