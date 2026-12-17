"""转写这一步的外壳：读声音这一步导出的音轨，交给选定的引擎转写人声。只在 vidoc speech 时跑：
转写整片的另写一份 speech.json，声音图表叠的是它，之后看声音不再识别；只听一段的不叠。

每次转写存一份，名字是这次的请求（引擎、语言、只听一段时的起止）。同样的请求、引擎和模型、vidoc
交给引擎的音频都没变，就沿用存下的，不再识别：换回原来的引擎不重传、不重计费。识别失败不动存下的。
vidoc 升级不作废它们：识别结果主要取决于引擎、模型和交给它的音频；vidoc 整理句子的写法变了也不
重转，省下重新识别的时间和云端的费用。存档的格式变了才重转、覆盖。旧版 vidoc 只留下整片的
speech.json，按当时的请求收进存档。

引擎一个文件一个，做的都是"音轨上要听的一段 → 带时间的句子"：音轨解成什么格式由引擎自己定
（whisper 要 16 kHz，豆包听原样的采样率，共用 impl/pyav_mono.py），时间加回全片、整理句子在这里
统一做，引擎只管识别和它自己的毛病。加一个引擎就在 impl/ 加一个文件、在 ENGINES 里登记一行。
"""

import logging
from collections.abc import Collection
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from vidoc import contract_io
from vidoc.contract_io import ContractError
from vidoc.split.sound import contract as sound_contract
from vidoc.split.speech import contract as out
from vidoc.split.speech import core
from vidoc.split.speech.impl import doubao, whisper_cpp
from vidoc.timeline.ids import Span

log = logging.getLogger(__name__)


class Engine(Protocol):
    """一个引擎模块要有的东西；模块本身就满足它，不写基类。"""

    # 写进 speech.json 和增量戳：换了引擎（或模型）就重转写
    NAME: str
    # vidoc 交给它的音频（采样率、编码），写进 speech.json：换了也重转写
    AUDIO: str
    # 要的密钥（云端引擎）；本地引擎为空
    KEY: out.Key | None
    # 把要听的音频传到哪里识别；在本机识别的为空
    CLOUD: str | None

    def languages(self) -> Collection[str]:
        """认的语言代码（ISO 639）。"""
        ...

    def recognize(
        self, track: Path, heard: Span, language: str | None, supplies: out.Supplies
    ) -> tuple[str | None, list[core.Line]]:
        """音轨上 heard 这一段：按什么语言听的和听到的句子，时间相对 heard 的开头。用不了以
        SpeechUnavailable 停下。"""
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


@dataclass(frozen=True)
class Transcribed:
    # 这次转写的名字：同样的请求（引擎、语言、时间段）同一个
    key: str
    speech: out.Speech
    # 沿用了之前存下的，这次没有识别（云端引擎也就没有上传）
    reused: bool


def kept(workdir: Path, ask: out.Ask, span: Span | None) -> Transcribed | None:
    """同样的请求转写过、还能沿用，就给出存下的那份：在、格式是现在的、引擎和模型没变、交给引擎的
    音频也没变。"""
    key = core.key(ask.engine, ask.language, span)
    archive = workdir / out.archived(key)
    if not archive.exists():
        return None
    try:
        speech = contract_io.read(archive, out.Speech)
    except ContractError as e:
        log.info("存下的转写用不了，重转并覆盖：%s", e)
        return None
    engine = ENGINES[ask.engine]
    if (speech.engine, speech.audio) != (engine.NAME, engine.AUDIO):
        log.info(
            "存下的转写是 %s 听 %s 转的，现在是 %s 听 %s，重转并覆盖",
            speech.engine, speech.audio, engine.NAME, engine.AUDIO,
        )  # fmt: skip
        return None
    return Transcribed(key, speech, True)


def run(workdir: Path, supplies: out.Supplies, ask: out.Ask, span: Span | None) -> Transcribed:
    """识别整条音轨（span 为空），或只听一段：从 span 的起点开始听，到终点为止，时间仍是全片的；
    识别出的存下。whisper 从哪开始听，结果就可能不一样（唱段尤其如此），起点由 agent 看过图表
    再挑；整片转写不受影响。"""
    key = core.key(ask.engine, ask.language, span)
    speech = _speech(workdir, supplies, ask, window=span)
    archive = workdir / out.archived(key)
    archive.parent.mkdir(exist_ok=True)
    contract_io.write(archive, speech)
    log.info(
        "转写完成 key=%s language=%s sentences=%d", key, speech.language, len(speech.sentences)
    )
    return Transcribed(key, speech, False)


def adopt(workdir: Path, language: str | None) -> Transcribed | None:
    """旧版 vidoc 转写整片时只写 speech.json、没有存档：按当时的请求存一份，之后同样的请求能不能
    沿用照 kept 的规矩（豆包当时收的是 16 kHz，会重转）。
    引擎按句子里记的认；language 是当时要求的语言（调用方从旧版的增量戳读出，没要求为空）。这个
    请求已经有存档、句子读不了、认不出引擎（如换过模型）就不动，交出 None。"""
    path = workdir / out.FILE
    if not path.exists():
        return None
    try:
        speech = contract_io.read(path, out.Speech)
    except ContractError as e:
        log.info("旧版留下的整片转写读不了，不收进存档：%s", e)
        return None
    engine = next((e for e, m in ENGINES.items() if speech.engine == m.NAME), None)
    if engine is None:
        log.info("旧版留下的整片转写用的 %s 现在没有，不收进存档", speech.engine)
        return None
    key = core.key(engine, language, None)
    archive = workdir / out.archived(key)
    if archive.exists():
        return None
    archive.parent.mkdir(exist_ok=True)
    contract_io.write(archive, speech)
    log.info("旧版留下的整片转写收进存档 key=%s", key)
    return Transcribed(key, speech, True)


def use(workdir: Path, speech: out.Speech) -> None:
    """整片的这一份叠进声音图表：另写一份 speech.json。"""
    contract_io.write(workdir / out.FILE, speech)


def _speech(workdir: Path, supplies: out.Supplies, ask: out.Ask, window: Span | None) -> out.Speech:
    """window 为 None 是整条音轨，句子裁进片长；给了就只听这一段，句子裁到段尾。要听的是空的（音轨
    没有声音，或这一段在音轨结束之后）就什么都没有，不必准备模型、不必上传。"""
    sound = contract_io.read(workdir / sound_contract.FILE, sound_contract.Sound)
    length_ms = round(sound.samples * 1000 / sound.rate)
    heard = window or Span(0, length_ms)
    engine = ENGINES[ask.engine]
    language, found = (
        (None, [])
        if heard.start_ms >= length_ms
        else engine.recognize(workdir / sound.track, heard, ask.language, supplies)
    )
    lines = core.tidy(found, heard.start_ms, heard.end_ms)
    return out.Speech(
        engine=engine.NAME,
        audio=engine.AUDIO,
        language=language if lines else None,
        sentences=[out.Sentence(start_ms=x.start_ms, end_ms=x.end_ms, text=x.text) for x in lines],
    )
