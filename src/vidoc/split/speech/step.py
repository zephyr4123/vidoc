"""转写这一步的外壳：读声音这一步导出的音轨，转写人声，写 speech.json。只在 vidoc audio --speech
时跑：转写过的视频之后不加 --speech 不再识别，图表照旧叠着这份结果。"""

import logging
from pathlib import Path

from vidoc import contract_io
from vidoc.split.sound import contract as sound_contract
from vidoc.split.speech import contract as out
from vidoc.split.speech import core
from vidoc.split.speech.impl import whisper_cpp

log = logging.getLogger(__name__)


def run(workdir: Path, models: Path) -> out.Speech:
    """models：模型放在哪（~/.vidoc/models/）。"""
    sound = contract_io.read(workdir / sound_contract.FILE, sound_contract.Sound)
    language, found = whisper_cpp.transcribe(workdir / sound.track, models)
    lines = core.tidy(found, round(sound.samples * 1000 / sound.rate))
    speech = out.Speech(
        engine=whisper_cpp.NAME,
        language=language if lines else None,
        sentences=[out.Sentence(start_ms=x.start_ms, end_ms=x.end_ms, text=x.text) for x in lines],
    )
    contract_io.write(workdir / out.FILE, speech)
    log.info("转写完成 language=%s sentences=%d", language, len(lines))
    return speech
