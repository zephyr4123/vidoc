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
    text = core.render(
        video(source),
        [core.MainSheet(s.file, tuple(c.id for c in s.cells)) for s in sheets.main],
        [core.ExtraSheet(s.second, len(s.cells)) for s in sheets.extra],
        str(workdir.resolve()),
        str(guide.resolve()),
    )
    contract_io.write_text(workdir / out.FILE, text)
    log.info("地图完成 main=%d extra=%d", len(sheets.main), len(sheets.extra))
    return text


def facts(workdir: Path) -> list[str]:
    """基本信息（vidoc info）：和地图开头同一份，只要取材。"""
    return core.facts(video(contract_io.read(workdir / probe_contract.FILE, probe_contract.Source)))


def video(source: probe_contract.Source) -> core.Video:
    """取材的结果换成排版要的事实。"""
    v = source.video
    screen = None
    if v is not None:
        width, height = v.upright
        picture = core.Picture(
            codec=v.codec,
            profile=v.profile,
            pixel_format=v.pixel_format,
            bit_depth=v.bit_depth,
            color_range=v.color_range,
            primaries=v.primaries,
            transfer=v.transfer,
            bit_rate=v.bit_rate,
        )
        screen = core.Screen(width, height, v.avg_fps, picture)
    return core.Video(
        name=Path(source.path).name,
        path=source.path,
        duration_ms=source.duration_ms,
        size_bytes=source.size_bytes,
        container=source.container,
        screen=screen,
        tracks=tuple(
            core.Track(
                codec=a.codec,
                profile=a.profile,
                rate=a.rate,
                channels=a.channels,
                layout=a.layout,
                bit_rate=a.bit_rate,
                language=a.language,
            )
            for a in source.audio
        ),
        used=next((i for i, a in enumerate(source.audio) if a.index == source.sound_index), None),
        subtitles=tuple(core.Subtitle(s.codec, s.language) for s in source.subtitles),
    )
