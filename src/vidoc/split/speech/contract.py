"""转写的输出：`.state/speech.json`，带时间的人声句子。

时间和画面在同一条时间轴上（毫秒，从画面流的起点算），声音图表把句子叠在图上、写进表里。
没识别出人声时语言为空、句子为空。
"""

from typing import Literal

from pydantic import BaseModel

FILE = ".state/speech.json"


class SpeechUnavailable(Exception):
    """转写要用的模型准备不了（如下载失败）。导出的音轨留着，重跑同一条命令会接着做。"""


class Sentence(BaseModel):
    start_ms: int
    end_ms: int
    # 引擎给的原文；whisper 标在唱的词上的 ♪、♫ 照样留着，下游据此数出带 ♪ 的句子
    text: str


class Speech(BaseModel):
    version: Literal[1] = 1
    # 用的引擎和模型，换了就重转写
    engine: str
    # 识别出的语言代码（zh、en……）；没识别出人声时为空
    language: str | None
    sentences: list[Sentence]
