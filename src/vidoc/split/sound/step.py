"""声音这一步的外壳：把取材选定的那条音轨导出成对齐时间轴的音轨，测整体响度，写 sound.json。"""

import logging
from pathlib import Path

from vidoc import contract_io
from vidoc.split.probe import contract as probe_contract
from vidoc.split.sound import contract as out
from vidoc.split.sound.impl import pyav_wav

log = logging.getLogger(__name__)


def run(workdir: Path, video: Path) -> out.Sound:
    """video 是调用方按指纹认出的原文件：不用 source.json 里记的路径，文件可能挪过位置。"""
    source = contract_io.read(workdir / probe_contract.FILE, probe_contract.Source)
    if source.sound_index is None:
        raise RuntimeError(f"{video.name} 没有音轨：调用方应先看 source.has_audio")
    # 0:00 和取材量片长用同一条流：有画面是画面，音频文件是这条音轨自己
    clock = source.video.index if source.video is not None else source.sound_index
    samples, loudness = pyav_wav.extract(
        video,
        clock,
        source.sound_index,
        source.duration_ms,
        out.RATE,
        workdir / out.TRACK,
    )
    sound = out.Sound(track=out.TRACK, rate=out.RATE, samples=samples, loudness=loudness)
    contract_io.write(workdir / out.FILE, sound)
    log.info("音轨已导出 samples=%d loudness=%s", samples, loudness)
    return sound
