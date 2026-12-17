"""地图这一步的外壳：按视频目录里实际有的东西，重写最上层的 README.md。

每条命令结束时都跑：读各步的契约和产物目录，排成"已有""还没有"，逐秒浏览过的再加逐秒的表。
内容没变就不动文件。命令输出末尾的状态和 vidoc info 用同一份清单。
"""

import logging
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel

from vidoc import contract_io
from vidoc.contract_io import ContractError
from vidoc.split.frames import contract as frames_contract
from vidoc.split.probe import contract as probe_contract
from vidoc.split.sound import contract as sound_contract
from vidoc.split.speech import contract as speech_contract
from vidoc.watch.audio import contract as audio_contract
from vidoc.watch.detail import contract as detail_contract
from vidoc.watch.grid import contract as grid_contract
from vidoc.watch.index import contract as out
from vidoc.watch.index import core, layers

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Indexed:
    """重写过的地图：排版要的事实、磁盘上有的东西、地图在哪。"""

    video: core.Video
    have: layers.Have
    readme: Path


def run(workdir: Path, guide: Path) -> Indexed:
    """guide：agent 的读法（skill 的 SKILL.md），地图只写事实，开头指过去。"""
    source = contract_io.read(workdir / probe_contract.FILE, probe_contract.Source)
    have, sheets = inventory(workdir)
    text = core.render(
        video(source),
        have,
        [core.MainSheet(s.file, tuple(c.id for c in s.cells)) for s in sheets.main]
        if sheets
        else [],
        [core.ExtraSheet(s.second, len(s.cells)) for s in sheets.extra] if sheets else [],
        str(workdir.resolve()),
        str(guide.resolve()),
    )
    readme = workdir / out.FILE
    if not readme.exists() or readme.read_text(encoding="utf-8") != text:
        contract_io.write_text(readme, text)
    log.info("地图完成 browsed=%s transcripts=%d", sheets is not None, len(have.transcripts))
    return Indexed(video(source), have, readme)


def listing(workdir: Path) -> list[str]:
    """vidoc list 里这个视频的一段：只读，不重写地图。"""
    source = contract_io.read(workdir / probe_contract.FILE, probe_contract.Source)
    have, _ = inventory(workdir)
    return core.listing(video(source), have)


def inventory(workdir: Path) -> tuple[layers.Have, grid_contract.Sheets | None]:
    """视频目录里实际有的，和逐秒浏览拼出的图（没跑过为空）。哪一层留下的记录读不了（旧版
    vidoc 的格式），记作旧版，这条命令照常做。"""
    stale: list[layers.Layer] = []

    def readable[M: BaseModel](name: str, model: type[M], layer: layers.Layer) -> M | None:
        path = workdir / name
        if not path.exists():
            return None
        try:
            return contract_io.read(path, model)
        except ContractError as e:
            log.info("%s 读不了，记作旧版：%s", name, e)
            if layer not in stale:
                stale.append(layer)
            return None

    sheets = readable(grid_contract.FILE, grid_contract.Sheets, layers.BROWSE)
    frames = readable(frames_contract.FILE, frames_contract.Frames, layers.BROWSE)
    browsed = None
    if sheets is not None and frames is not None:
        browsed = layers.Browsed(
            mains=len(sheets.main),
            extras=len(sheets.extra),
            budget=frames.params.budget,
            size=_size(workdir / grid_contract.MAIN_DIR) + _size(workdir / grid_contract.EXTRA_DIR),
        )
    track = workdir / sound_contract.TRACK
    track_size = track.stat().st_size if track.exists() else None
    charts = None
    audio = readable(audio_contract.FILE, audio_contract.Audio, layers.CHARTS)
    if audio is not None:
        charts = layers.Charted(
            minutes=len(audio.minutes),
            first=audio.minutes[0].chart,
            zooms=len(list((workdir / audio_contract.DIR).glob(audio_contract.ZOOM_CHARTS))),
            size=_size(workdir / audio_contract.DIR) - (track_size or 0),
        )
    transcripts: list[layers.Said] = []
    old_transcripts: list[str] = []
    kept: dict[str, speech_contract.Speech] = {}
    for path in sorted((workdir / speech_contract.ARCHIVE).glob("*.json")):
        try:
            kept[path.stem] = contract_io.read(path, speech_contract.Speech)
            transcripts.append(_said(path.stem, kept[path.stem]))
        except ContractError as e:
            log.info("%s 读不了，同样的请求再转写时重转：%s", path, e)
            old_transcripts.append(audio_contract.transcript_file(path.stem))
    # 最近一次整片转写：有存档就是存档里的那份；旧版只留下它、没有存档的，也算一份
    whole = None
    if in_use := readable(speech_contract.FILE, speech_contract.Speech, layers.SPEECH):
        key = next((k for k, s in kept.items() if s == in_use), None)
        whole = _said(key, in_use)
        if key is None:
            transcripts.append(whole)
    # 转写按份存：有一份读得了就算已有；一份都读不了，这一层才是读不了的旧版记录
    if transcripts and layers.SPEECH in stale:
        stale.remove(layers.SPEECH)
    elif not transcripts and old_transcripts and layers.SPEECH not in stale:
        stale.append(layers.SPEECH)
    # 声音图表叠的：画图时叠上的才算，之后才转写的要等重画
    drawn = audio is not None and audio_contract.drawn(audio, workdir)
    details = sorted((workdir / detail_contract.DIR).glob(detail_contract.IMAGES))
    have = layers.Have(
        browsed=browsed,
        picture_changes=(workdir / frames_contract.INFO_FILE).exists(),
        charts=charts,
        track=track_size,
        transcripts=tuple(transcripts),
        overlaid=whole if drawn else None,
        details=len(details),
        detail_size=sum(p.stat().st_size for p in details),
        stale=tuple(stale),
        stale_transcripts=tuple(old_transcripts),
    )
    return have, sheets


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


def _said(key: str | None, speech: speech_contract.Speech) -> layers.Said:
    """key：存下的这份转写的名字，全文按它命名；旧版留下的整片转写没有存档，为空。"""
    return layers.Said(
        file=audio_contract.transcript_file(key) if key else None,
        engine=speech.engine,
        language=speech.language,
        sentences=len(speech.sentences),
    )


def _size(path: Path) -> int:
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())
