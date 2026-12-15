"""地图这一步的外壳：读 source.json 和 sheets.json，写视频目录最上层的 README.md。"""

import logging
from pathlib import Path

from vidoc import contract_io
from vidoc.split.probe import contract as probe_contract
from vidoc.watch.grid import contract as grid_contract
from vidoc.watch.index import contract as out
from vidoc.watch.index import core

log = logging.getLogger(__name__)


def run(workdir: Path, guide: Path) -> str:
    """guide：agent 的读法（skill 的 SKILL.md），地图只写事实，开头指过去。"""
    source = contract_io.read(workdir / probe_contract.FILE, probe_contract.Source)
    sheets = contract_io.read(workdir / grid_contract.FILE, grid_contract.Sheets)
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
        str(workdir.resolve()),
        str(guide.resolve()),
    )
    contract_io.write_text(workdir / out.FILE, text)
    log.info("地图完成 main=%d extra=%d", len(sheets.main), len(sheets.extra))
    return text
