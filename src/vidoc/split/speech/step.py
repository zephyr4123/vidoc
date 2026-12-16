"""转写这一步的外壳：读声音这一步导出的音轨，转写人声，写 speech.json。只在 vidoc audio --speech
时跑：转写过的视频之后不加 --speech 不再识别，图表照旧叠着这份结果。按需单独转写一段（alone）
不写文件，结果只叠在那一段放大的图表上。"""

import logging
from pathlib import Path

from vidoc import contract_io
from vidoc.split.sound import contract as sound_contract
from vidoc.split.speech import contract as out
from vidoc.split.speech import core
from vidoc.split.speech.impl import whisper_cpp
from vidoc.timeline.ids import Span

log = logging.getLogger(__name__)


def run(workdir: Path, models: Path) -> out.Speech:
    """models：模型放在哪（~/.vidoc/models/）。"""
    sound = contract_io.read(workdir / sound_contract.FILE, sound_contract.Sound)
    speech = _speech(workdir / sound.track, models, None, round(sound.samples * 1000 / sound.rate))
    contract_io.write(workdir / out.FILE, speech)
    log.info("转写完成 language=%s sentences=%d", speech.language, len(speech.sentences))
    return speech


def alone(workdir: Path, models: Path, span: Span) -> out.Speech:
    """单独转写一段：从 span 的起点开始听，到终点为止，时间仍是全片的。whisper 从哪开始听，结果
    就可能不一样（唱段尤其如此），起点由 agent 看过图表再挑；整片转写不受影响。"""
    sound = contract_io.read(workdir / sound_contract.FILE, sound_contract.Sound)
    speech = _speech(workdir / sound.track, models, span, span.end_ms)
    log.info(
        "单独转写完成 span=%s language=%s sentences=%d",
        span,
        speech.language,
        len(speech.sentences),
    )
    return speech


def _speech(track: Path, models: Path, window: Span | None, end_ms: int) -> out.Speech:
    language, found = whisper_cpp.transcribe(track, models, window)
    lines = core.tidy(found, end_ms)
    return out.Speech(
        engine=whisper_cpp.NAME,
        language=language if lines else None,
        sentences=[out.Sentence(start_ms=x.start_ms, end_ms=x.end_ms, text=x.text) for x in lines],
    )
