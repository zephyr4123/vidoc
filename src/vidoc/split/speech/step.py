"""转写这一步的外壳：读 source.json，有音轨就转写，写 speech.json。"""

import logging
from pathlib import Path

from vidoc import contract_io
from vidoc.split.probe import contract as probe_contract
from vidoc.split.speech import contract as out
from vidoc.split.speech import core
from vidoc.split.speech.impl import whisper_cpp

log = logging.getLogger(__name__)


def run(workdir: Path, models: Path) -> out.Speech:
    """models：模型放在哪（~/.vidoc/models/），没有音轨的视频用不到它。"""
    source = contract_io.read(workdir / probe_contract.FILE, probe_contract.Source)
    language, lines = None, []
    if source.has_audio:
        heard = whisper_cpp.transcribe(Path(source.path), source.video.index, models)
        language, lines = heard.language, core.tidy(heard.lines, source.duration_ms)
    speech = out.Speech(
        engine=whisper_cpp.NAME,
        language=language if lines else None,
        sentences=[out.Sentence(start_ms=x.start_ms, end_ms=x.end_ms, text=x.text) for x in lines],
    )
    contract_io.write(workdir / out.FILE, speech)
    log.info("转写完成 audio=%s language=%s sentences=%d", source.has_audio, language, len(lines))
    return speech
