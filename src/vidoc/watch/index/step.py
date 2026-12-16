"""地图这一步的外壳：读 source.json、sheets.json、speech.json，写视频目录最上层的 README.md
和 speech/ 里每分钟的人声。"""

import logging
import shutil
from pathlib import Path

from vidoc import contract_io
from vidoc.split.probe import contract as probe_contract
from vidoc.split.speech import contract as speech_contract
from vidoc.watch.grid import contract as grid_contract
from vidoc.watch.index import contract as out
from vidoc.watch.index import core

log = logging.getLogger(__name__)


def run(workdir: Path, guide: Path) -> str:
    """guide：agent 的读法（skill 的 SKILL.md），地图只写事实，开头指过去。"""
    source = contract_io.read(workdir / probe_contract.FILE, probe_contract.Source)
    sheets = contract_io.read(workdir / grid_contract.FILE, grid_contract.Sheets)
    heard = contract_io.read(workdir / speech_contract.FILE, speech_contract.Speech)
    speech = core.Speech(
        heard.language,
        tuple(core.Sentence(s.start_ms, s.end_ms, s.text) for s in heard.sentences),
    )
    v = source.video
    width, height = (v.height, v.width) if v.rotation % 180 else (v.width, v.height)
    text = core.render(
        core.Video(
            name=Path(source.path).name,
            path=source.path,
            duration_ms=source.duration_ms,
            width=width,
            height=height,
            fps=v.avg_fps,
            has_audio=source.has_audio,
        ),
        [core.MainSheet(s.file, s.minute, tuple(c.id for c in s.cells)) for s in sheets.main],
        [core.ExtraSheet(s.file, s.minute, s.second, len(s.cells)) for s in sheets.extra],
        speech,
        str(workdir.resolve()),
        str(guide.resolve()),
    )
    # 上次的人声页和这次可能不同（转写重跑过），整目录重建；没有人声就不留这个目录
    if (workdir / out.SPEECH_DIR).exists():
        shutil.rmtree(workdir / out.SPEECH_DIR)
    for file, page in core.speech_pages(speech):
        (workdir / file).parent.mkdir(parents=True, exist_ok=True)
        contract_io.write_text(workdir / file, page)
    contract_io.write_text(workdir / out.FILE, text)
    log.info("地图完成 main=%d extra=%d", len(sheets.main), len(sheets.extra))
    return text
