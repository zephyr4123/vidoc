"""转写的输出：`.state/speech.json`，带时间的人声句子。

时间和画面在同一条时间线上（毫秒，从画面流的起点算），地图按它排出 `speech/` 里每分钟的文字。
没有音轨时语言为空、句子为空；有音轨但没识别出人声，句子也为空。
"""

from typing import Literal

from pydantic import BaseModel

FILE = ".state/speech.json"


class SpeechUnavailable(Exception):
    """转写要用的模型准备不了（如下载失败）。画面部分不受影响，重跑同一条命令会接着做。"""


class Sentence(BaseModel):
    start_ms: int
    end_ms: int
    text: str


class Speech(BaseModel):
    version: Literal[1] = 1
    # 用的引擎和模型，换了就重转写
    engine: str
    # 识别出的语言代码（zh、en……）；没有音轨或没识别出人声时可能为空
    language: str | None
    sentences: list[Sentence]
