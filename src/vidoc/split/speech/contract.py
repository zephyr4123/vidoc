"""转写的输出：`.state/speech.json`，带时间的人声句子；还有要转写时说清的事：用哪个引擎、按什么
语言听、引擎要用的东西在哪。

时间和画面在同一条时间轴上（毫秒，从画面流的起点算），声音图表把句子叠在图上、写进表里。
没识别出人声时语言为空、句子为空。
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

FILE = ".state/speech.json"

# whisper 在本机离线识别；doubao 把要听的音频传到豆包语音（火山引擎）识别
EngineName = Literal["whisper", "doubao"]
ENGINES: tuple[EngineName, ...] = ("whisper", "doubao")
DEFAULT_ENGINE: EngineName = "whisper"


class SpeechUnavailable(Exception):
    """转写用不了：模型下载失败、没有密钥、断网、云端拒绝或等太久。导出的音轨留着，重跑同一条命令
    会接着做。"""


class LanguageUnknown(ValueError):
    """选的引擎不认这个语言代码。"""


@dataclass(frozen=True)
class Ask:
    """要转写：用哪个引擎；按什么语言听（ISO 639 代码，如 zh、en、ko、yue），不给就由引擎自己定。"""

    engine: EngineName = DEFAULT_ENGINE
    language: str | None = None


@dataclass(frozen=True)
class Supplies:
    """引擎要用的东西在 ~/.vidoc/ 里的位置：本地引擎的模型，云端引擎的密钥。"""

    models: Path
    keys: Path


class Sentence(BaseModel):
    start_ms: int
    end_ms: int
    # 引擎给的原文；whisper 标在唱的词上的 ♪、♫ 照样留着，下游据此数出带 ♪ 的句子
    text: str


class Speech(BaseModel):
    version: Literal[1] = 1
    # 用的引擎和模型，换了就重转写
    engine: str
    # 按什么语言转写的：指定了就是指定的，没指定是引擎自己认的（whisper 听开头 30 秒认一种）；
    # 引擎不定一种（豆包不指定时按中英文和方言听）或没识别出人声时为空
    language: str | None
    sentences: list[Sentence]
