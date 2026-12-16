"""整理识别出的句子：去掉空句和只标了一种声音的句子，裁进片长，按开始时间排好。

模型给的时间可能超出片长（片尾之后、结束早于开始），这里统一收进 [0, 片长]。
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass

# whisper 把没人说话的段落写成一个标注：[BLANK_AUDIO]、(upbeat music)、（音乐）、♪……去掉它们就空了
_ANNOTATION = re.compile(r"\([^)]*\)|\[[^\]]*\]|（[^）]*）|【[^】]*】|[♪♫\s]")


@dataclass(frozen=True)
class Line:
    start_ms: int
    end_ms: int
    text: str


def tidy(lines: Iterable[Line], duration_ms: int) -> list[Line]:
    kept = []
    for line in lines:
        text = line.text.strip()
        if not _ANNOTATION.sub("", text) or line.start_ms >= duration_ms:
            continue
        start = max(line.start_ms, 0)
        end = min(max(line.end_ms, start), duration_ms)
        kept.append(Line(start, end, text))
    return sorted(kept, key=lambda line: (line.start_ms, line.end_ms))
