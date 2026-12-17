"""转写的输出：每次转写一份 `.state/speech/<名字>.json`，名字是这次的请求（引擎、语言、只听一段
时的起止）；最近一次转写整片的那份另存 `.state/speech.json`，声音图表叠的是它。还有要转写时说清的
事：用哪个引擎、按什么语言听、引擎要用的东西在哪。

各引擎的输出都换成同一种东西：一句一条，起止毫秒和文字，外加按什么语言听的。引擎多给的（豆包的
每词时间、说话人）不进契约：下游用不到，少一样就少一处会错的地方。时间和画面在同一条时间轴上
（毫秒，从画面流的起点算），声音图表把句子叠在图上、写进表里。没识别出人声时语言为空、句子为空。
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

FILE = ".state/speech.json"
ARCHIVE = ".state/speech"


def archived(key: str) -> str:
    """名字为 key 的那次转写放在哪（相对视频目录）。"""
    return f"{ARCHIVE}/{key}.json"


class SpeechUnavailable(Exception):
    """转写用不了：模型下载失败、没有密钥、断网、云端拒绝或等太久。导出的音轨留着，重跑同一条命令
    会接着做。"""


class LanguageUnknown(ValueError):
    """选的引擎不认这个语言代码。"""


@dataclass(frozen=True)
class Ask:
    """要转写：用哪个引擎（转写这一步登记的名字）；按什么语言听（ISO 639 代码，如 zh、en、ko），
    没给就由引擎自己定。"""

    engine: str
    language: str | None


@dataclass(frozen=True)
class Key:
    """云端引擎要的密钥：密钥文件里那一行的变量名，和去哪里申请（没有密钥时写在提示里）。"""

    variable: str
    source: str


@dataclass(frozen=True)
class Supplies:
    """引擎要用的东西：本地引擎的模型放在哪；云端引擎的密钥，由调用方从设置层（vidoc.config）取来，
    不要密钥的引擎为空。真要识别时才取：沿用之前的转写不必有密钥。"""

    models: Path
    key: str | None


class Sentence(BaseModel):
    start_ms: int
    end_ms: int
    # 引擎给的原文；whisper 标在唱的词上的 ♪、♫ 照样留着，下游据此数出带 ♪ 的句子
    text: str


class Speech(BaseModel):
    version: Literal[1] = 1
    # 用的引擎和模型，换了就重转写
    engine: str
    # vidoc 交给引擎的音频（采样率、编码）。引擎和模型没变、交的音频变了，结果也会变（豆包听 16 kHz
    # 转不出 promo-3 的 rap），换了也重转写。2026-12-17 之前的 vidoc 不记这一项，那时各引擎收的
    # 都是 16 kHz 单声道
    audio: str = "16 kHz 单声道"
    # 按什么语言转写的：指定了就是指定的，没指定是引擎自己认的（whisper 听开头 30 秒认一种）；
    # 引擎不定一种（豆包不指定时按中英文和方言听）或没识别出人声时为空。状态行把它写出来，和画面、
    # 标题对不上就是听错了语言，换个语言重转
    language: str | None
    sentences: list[Sentence]
