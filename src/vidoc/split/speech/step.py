"""转写这一步的外壳：读声音这一步导出的音轨，交给选定的引擎转写人声，写 speech.json。只在 vidoc
audio --speech 时跑：转写过的视频之后不加 --speech 不再识别，图表照旧叠着这份结果。按需单独转写一段
（alone）不写文件，结果只叠在那一段放大的图表上。

引擎一个文件一个，做的都是"16 kHz 单声道的人声 → 带时间的句子"：换成 16 kHz、截出要听的一段、
时间加回全片、整理句子都在这里统一做，引擎只管识别和它自己的毛病。加一个引擎就在 impl/ 加一个
文件、在 ENGINES 里登记一行。
"""

import logging
from collections.abc import Collection
from pathlib import Path
from typing import Protocol

import numpy as np

from vidoc import contract_io
from vidoc.split.sound import contract as sound_contract
from vidoc.split.speech import contract as out
from vidoc.split.speech import core
from vidoc.split.speech.impl import doubao, pyav_16k, whisper_cpp
from vidoc.timeline.ids import Span

log = logging.getLogger(__name__)


class Engine(Protocol):
    """一个引擎模块要有的东西；模块本身就满足它，不写基类。"""

    # 写进 speech.json 和增量戳：换了引擎（或模型）就重转写
    NAME: str
    # 要的密钥（云端引擎）；本地引擎为空
    KEY: out.Key | None

    def languages(self) -> Collection[str]:
        """认的语言代码（ISO 639）。"""
        ...

    def recognize(
        self, samples: np.ndarray, language: str | None, supplies: out.Supplies
    ) -> tuple[str | None, list[core.Line]]:
        """按什么语言听的和听到的句子，时间相对 samples 的开头。用不了以 SpeechUnavailable 停下。"""
        ...


# whisper 在本机离线识别；doubao 把要听的音频传到豆包语音（火山引擎）识别。不写 --engine 用默认的
ENGINES: dict[str, Engine] = {"whisper": whisper_cpp, "doubao": doubao}
DEFAULT_ENGINE = "whisper"


def check(ask: out.Ask) -> None:
    """引擎认不认这个语言：命令在动手之前核对，写错了不必先导出音轨。"""
    if ask.language is None:
        return
    known = ENGINES[ask.engine].languages()
    if ask.language not in known:
        raise out.LanguageUnknown(
            f"{ask.engine} 不认语言 {ask.language}；它认的语言代码：{'、'.join(sorted(known))}"
        )


def impl(ask: out.Ask) -> str:
    """进增量戳的实现：引擎和语言，换了哪个都重转写。"""
    return f"{ENGINES[ask.engine].NAME} language={ask.language or '引擎自定'}"


def run(workdir: Path, supplies: out.Supplies, ask: out.Ask) -> out.Speech:
    """转写整条音轨，写 speech.json。"""
    speech = _speech(workdir, supplies, ask, window=None)
    contract_io.write(workdir / out.FILE, speech)
    log.info(
        "转写完成 engine=%s language=%s sentences=%d",
        ask.engine, speech.language, len(speech.sentences),
    )  # fmt: skip
    return speech


def alone(workdir: Path, supplies: out.Supplies, ask: out.Ask, span: Span) -> out.Speech:
    """单独转写一段：从 span 的起点开始听，到终点为止，时间仍是全片的。whisper 从哪开始听，结果
    就可能不一样（唱段尤其如此），起点由 agent 看过图表再挑；整片转写不受影响。"""
    speech = _speech(workdir, supplies, ask, window=span)
    log.info(
        "单独转写完成 span=%s engine=%s language=%s sentences=%d",
        span, ask.engine, speech.language, len(speech.sentences),
    )  # fmt: skip
    return speech


def _speech(workdir: Path, supplies: out.Supplies, ask: out.Ask, window: Span | None) -> out.Speech:
    """window 为 None 是整条音轨，句子裁进片长；给了就只听这一段，句子裁到段尾。要听的是空的就什么都
    没有，不必准备模型、不必上传。"""
    sound = contract_io.read(workdir / sound_contract.FILE, sound_contract.Sound)
    samples = pyav_16k.load(workdir / sound.track)
    start_ms, end_ms = 0, round(sound.samples * 1000 / sound.rate)
    if window is not None:
        start_ms, end_ms = window.start_ms, window.end_ms
        rate = pyav_16k.SAMPLE_RATE
        samples = samples[start_ms * rate // 1000 : end_ms * rate // 1000]
    engine = ENGINES[ask.engine]
    language, found = (
        (None, []) if samples.size == 0 else engine.recognize(samples, ask.language, supplies)
    )
    lines = core.tidy(found, start_ms, end_ms)
    return out.Speech(
        engine=engine.NAME,
        language=language if lines else None,
        sentences=[out.Sentence(start_ms=x.start_ms, end_ms=x.end_ms, text=x.text) for x in lines],
    )
