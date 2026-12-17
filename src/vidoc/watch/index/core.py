"""地图的排版：这个视频目录的目录。基本信息，已有的（放在哪、用什么参数或引擎、占多大），
还没有的（哪条命令出、要多久、能给什么）；逐秒浏览过的，最后是全片一张逐秒的表。

地图只写这个视频的事实；换个视频还原样成立的读法都在 skill 里，开头一行指过去。
地图生成后一直留着，读法写进来，vidoc 升级后它就过时了。只排文字，不碰文件。
"""

from collections.abc import Mapping
from dataclasses import dataclass

from vidoc.timeline.ids import parse_second, timestamp
from vidoc.watch.index import layers

# 高动态范围按传递特性认：HLG（ARIB STD-B67）和 PQ（SMPTE ST 2084）
_HDR = {"ARIB_STD_B67": "HLG", "SMPTE2084": "PQ"}
_RANGES = {"limited": "有限范围", "full": "全范围"}
_LAYOUTS = {"mono": "单声道", "stereo": "立体声"}
# 取材记下的编码为空：这条流 FFmpeg 解不了
_UNDECODABLE = "FFmpeg 解不了的编码"


@dataclass(frozen=True)
class Picture:
    """画面的编码事实；色彩标记用 FFmpeg 的枚举名，没标为空。"""

    codec: str
    profile: str | None
    pixel_format: str
    bit_depth: int
    color_range: str | None
    primaries: str | None
    transfer: str | None
    bit_rate: int | None


@dataclass(frozen=True)
class Track:
    """一条音轨；codec 为空是 FFmpeg 解不了的编码，其余也都为空。"""

    codec: str | None
    profile: str | None
    rate: int | None
    channels: int | None
    layout: str | None
    bit_rate: int | None
    language: str | None


@dataclass(frozen=True)
class Subtitle:
    codec: str | None
    language: str | None


@dataclass(frozen=True)
class Screen:
    """画面：转正后的宽高、平均帧率和编码。"""

    width: int
    height: int
    fps: float
    picture: Picture


@dataclass(frozen=True)
class Video:
    name: str
    path: str
    duration_ms: int
    size_bytes: int
    container: str
    # 音频文件没有画面
    screen: Screen | None
    tracks: tuple[Track, ...]
    # vidoc 用的是 tracks 里的第几条（从 0 数）；没有音轨为空
    used: int | None
    subtitles: tuple[Subtitle, ...]


@dataclass(frozen=True)
class MainSheet:
    file: str
    # 这张图上按顺序排的秒的编号
    seconds: tuple[str, ...]


@dataclass(frozen=True)
class ExtraSheet:
    """有补充图的一秒：秒的编号和这一秒里的断点数。路径由编号定，规则在 skill 里。"""

    second: str
    breaks: int


def render(
    video: Video,
    have: layers.Have,
    mains: list[MainSheet],
    extras: list[ExtraSheet],
    base: str,
    guide: str,
) -> str:
    """base：视频目录的绝对路径。产物在 ~/.vidoc/ 里而 agent 的工作目录在别处，
    开头写明它，地图里其余的相对路径才找得到。guide：读法（skill）的绝对路径。
    mains、extras：逐秒浏览过才有。
    """
    lines = [
        f"# {video.name}",
        "",
        f"本目录：`{base}/`，下面的路径都相对它。",
        "这是 vidoc 给这个视频生成的目录，每条 vidoc 命令结束时按这里实际有的重写；"
        f"读法见 `{guide}`。",
        "",
        f"{'原视频' if video.screen else '原文件'}：`{video.path}`",
        "",
        *facts(video),
        "",
        "## 已有",
        "",
        *layers.listed(have),
    ]
    if stale := layers.unreadable(have):
        lines += ["", "## 读不了的旧版记录", "", *stale]
    if gaps := layers.wanting(shape(video), have):
        lines += ["", "## 还没有", "", *gaps]
    if mains:
        lines += [
            "",
            "## 逐秒",
            "",
            f"主线图 {len(mains)} 张；补充图 {len(extras)} 张",
            "",
            "| 主线图 | 覆盖 | 有补充图的秒 |",
            "|---|---|---|",
        ]
        extra_by_second = {e.second: e for e in extras}
        for page in mains:
            lines.append(
                f"| `{page.file}` | {page.seconds[0]}–{page.seconds[-1]} | "
                f"{' · '.join(_runs(page.seconds, extra_by_second)) or '—'} |"
            )
    return "\n".join(lines) + "\n"


def shape(video: Video) -> layers.Shape:
    fps = video.screen.fps if video.screen else None
    return layers.Shape(video.duration_ms, fps, video.used is not None)


def info(video: Video, have: layers.Have, readme: str) -> list[str]:
    """vidoc info：基本信息，已有、还没有各一行，地图在哪。"""
    return [*facts(video), *layers.summary(shape(video), have), f"地图：{readme}"]


def listing(video: Video, have: layers.Have) -> list[str]:
    """vidoc list 里一个视频：原视频在哪，片长、已有的和读不了的旧版记录。"""
    return [
        f"{'原视频' if video.screen else '原文件'}：{video.path}",
        " · ".join([timestamp(video.duration_ms), *layers.kept(have)]),
    ]


def tail(command: str, fresh: bool, video: Video, have: layers.Have, readme: str) -> list[str]:
    """命令输出的末尾。第一次碰这个视频（fresh）：基本信息的概况，加上全部层的有没有和代价；
    之后只给和这条命令有关的状态，最多一行。"""
    if fresh:
        tracks = f"音轨 {len(video.tracks)} 条" if video.tracks else "没有音轨"
        subtitles = f"内嵌字幕 {len(video.subtitles)} 条" if video.subtitles else "没有内嵌字幕"
        return [
            f"{'视频' if video.screen else '音频'}：{facts(video)[0]} · {tracks} · {subtitles}",
            *(f"  {line}" for line in layers.summary(shape(video), have)),
            f"  地图：{readme}",
        ]
    line = layers.status(command, shape(video), have)
    return [line] if line else []


def facts(video: Video) -> list[str]:
    """基本信息，一样一行：时长和画面、文件、编码、全部音轨、内嵌字幕。
    地图开头和 vidoc info 用同一份。"""
    shape = video.screen
    overview = timestamp(video.duration_ms) + (
        " · 没有画面（音频文件）"
        if shape is None
        else f" · {shape.width}×{shape.height} {_orientation(shape)} · {shape.fps:g} 帧/秒"
    )
    return [
        overview,
        # 大小和码率同一个十进制口径，拿这一行的数验算对得上
        f"文件：{video.container} · {layers.megabytes(video.size_bytes)}"
        f" · 平均 {_bits(video.size_bytes * 8_000 // video.duration_ms)}",
        *([f"画面：{_picture(shape.picture)}"] if shape else []),
        _tracks(video.tracks, video.used),
        *_subtitles(video.subtitles),
    ]


def _runs(seconds: tuple[str, ...], extra_by_second: Mapping[str, ExtraSheet]) -> list[str]:
    """这张主线图上有补充图的秒：连着的几秒合成一段，写首尾和这几秒一共变了几次。"""
    runs: list[list[ExtraSheet]] = []
    last: int | None = None
    for second in seconds:
        extra = extra_by_second.get(second)
        if extra is None:
            continue
        n = parse_second(second)
        if last is not None and n == last + 1:
            runs[-1].append(extra)
        else:
            runs.append([extra])
        last = n
    return [
        f"{run[0].second}{f'–{run[-1].second}' if len(run) > 1 else ''} "
        f"+{sum(e.breaks for e in run)}"
        for run in runs
    ]


def _picture(p: Picture) -> str:
    pixels = "，".join([f"{p.bit_depth} 位", *([_RANGES[p.color_range]] if p.color_range else [])])
    parts = [_named(p.codec, p.profile), f"{p.pixel_format}（{pixels}）"]
    if p.primaries:
        parts.append(f"色域 {p.primaries}")
    if p.transfer in _HDR:
        parts.append(f"HDR（{_HDR[p.transfer]}）")
    if p.bit_rate:
        parts.append(_bits(p.bit_rate))
    return " · ".join(parts)


def _tracks(tracks: tuple[Track, ...], used: int | None) -> str:
    """一条就直接写；几条时都列出来，写明 vidoc 用的是哪一条（声音图和转写都来自它）。"""
    if not tracks:
        return "音轨：无"
    if len(tracks) == 1:
        return f"音轨：{track_text(tracks[0])}"
    listed = [
        f"{'vidoc 用' if i == used else ''}第 {i + 1} 条，{track_text(t)}"
        for i, t in enumerate(tracks)
    ]
    return f"音轨 {len(tracks)} 条：" + "；".join(listed)


def track_text(t: Track) -> str:
    """一条音轨的编码、采样率、声道、码率、语言；音频文件没有地图，vidoc audio 的输出也用它。"""
    if t.codec is None:
        return _UNDECODABLE
    parts = [_named(t.codec, t.profile)]
    if t.rate and t.channels:
        layout = _LAYOUTS.get(t.layout or "") or f"{t.channels} 声道（{t.layout}）"
        parts.append(f"{t.rate / 1000:g} kHz {layout}")
    if t.bit_rate:
        parts.append(_bits(t.bit_rate))
    if t.language:
        parts.append(t.language)
    return " · ".join(parts)


def _subtitles(subtitles: tuple[Subtitle, ...]) -> list[str]:
    """有内嵌字幕才写一行。"""
    if not subtitles:
        return []
    listed = [" · ".join(x for x in (s.codec or _UNDECODABLE, s.language) if x) for s in subtitles]
    return [f"内嵌字幕 {len(subtitles)} 条：" + "；".join(listed)]


def _named(codec: str, profile: str | None) -> str:
    return f"{codec} {profile}" if profile else codec


def _bits(per_second: int) -> str:
    """码率取三位有效数字：4.34 Mbps、317 kbps；取整后到了 1000 kbps 就写 1 Mbps。"""
    if per_second >= 999_500:
        return f"{per_second / 1_000_000:.3g} Mbps"
    return f"{per_second / 1_000:.3g} kbps"


def _orientation(shape: Screen) -> str:
    if shape.width == shape.height:
        return "方形"
    return "竖屏" if shape.height > shape.width else "横屏"
