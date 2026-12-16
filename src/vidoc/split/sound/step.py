"""声音这一步的外壳：读 source.json，把第一条音轨导出成对齐画面的音轨，写 sound.json。"""

import logging
from pathlib import Path

from vidoc import contract_io
from vidoc.split.probe import contract as probe_contract
from vidoc.split.sound import contract as out
from vidoc.split.sound.impl import pyav_wav

log = logging.getLogger(__name__)


def run(workdir: Path) -> out.Sound:
    source = contract_io.read(workdir / probe_contract.FILE, probe_contract.Source)
    if not source.has_audio:
        raise out.NoAudio(f"{Path(source.path).name} 没有音轨")
    got = pyav_wav.extract(
        Path(source.path), source.video.index, source.duration_ms, out.RATE, workdir / out.TRACK
    )
    sound = out.Sound(
        track=out.TRACK,
        rate=out.RATE,
        samples=got.samples,
        source_rate=got.source_rate,
        source_channels=got.source_channels,
        offset_ms=got.offset_ms,
    )
    contract_io.write(workdir / out.FILE, sound)
    log.info("音轨已导出 samples=%d offset_ms=%d", got.samples, got.offset_ms)
    return sound
