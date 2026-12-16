"""地图的排版：把视频概况、每分钟有哪些图和几句人声写成一份简短的 Markdown，
人声的文字按分钟另排成 `speech/` 里的一页页。

地图只写这个视频的事实；换个视频还原样成立的读法都在 skill 里，开头一行指过去。
地图生成后一直留着，读法写进来，vidoc 升级后它就过时了。只排文字，不碰文件。
"""

from collections import Counter
from dataclasses import dataclass
from itertools import groupby

from vidoc.timeline.ids import timestamp
from vidoc.watch.index.contract import speech_file


@dataclass(frozen=True)
class Video:
    name: str
    path: str
    duration_ms: int
    width: int
    height: int
    fps: float
    has_audio: bool


@dataclass(frozen=True)
class MainSheet:
    file: str
    minute: int
    # 这张图上按顺序排的秒的编号
    seconds: tuple[str, ...]


@dataclass(frozen=True)
class ExtraSheet:
    file: str
    minute: int
    second: str
    breaks: int


@dataclass(frozen=True)
class Sentence:
    start_ms: int
    end_ms: int
    text: str


@dataclass(frozen=True)
class Speech:
    # 识别出的语言代码；没有人声时为空
    language: str | None
    sentences: tuple[Sentence, ...]


def render(
    video: Video,
    mains: list[MainSheet],
    extras: list[ExtraSheet],
    speech: Speech,
    base: str,
    guide: str,
) -> str:
    """base：视频目录的绝对路径。产物在 ~/.vidoc/ 里而 agent 的工作目录在别处，
    开头写明它，地图里其余的相对路径才找得到。guide：读法（skill）的绝对路径。
    """
    lines = [
        f"# {video.name}",
        "",
        f"本目录：`{base}/`，下面的路径都相对它。",
        f"这是 vidoc 生成的视频地图，读法见 `{guide}`。",
        "",
        f"原视频：`{video.path}`",
        "",
        f"{timestamp(video.duration_ms)} · {video.width}×{video.height} {_orientation(video)}"
        f" · {video.fps:g} 帧/秒 · {_audio(video, speech)}",
        "",
        f"主线图 {len(mains)} 张；补充图 {len(extras)} 张"
        + (f"；人声 {len(speech.sentences)} 句" if speech.sentences else ""),
    ]
    said = Counter(_minute(s) for s in speech.sentences)
    extra_by_second = {e.second: e for e in extras}
    for minute, group in groupby(mains, key=lambda m: m.minute):
        pages = list(group)
        own = [e for e in extras if e.minute == minute]
        count = f"主线图 {len(pages)} 张；"
        if own:
            folder = own[0].file.rsplit("/", 1)[0]
            count += f"补充图 {len(own)} 张，在 `{folder}/`"
        else:
            count += "没有补充图"
        if said[minute]:
            count += f"；人声 {said[minute]} 句，在 `{speech_file(minute)}`"
        elif speech.sentences:
            count += "；这一分钟没有人声"
        lines += [
            "",
            f"## 第 {minute} 分钟（{pages[0].seconds[0]}–{pages[-1].seconds[-1]}）",
            "",
            count,
            "",
            "| 主线图 | 覆盖 | 有补充图的秒 |",
            "|---|---|---|",
        ]
        for page in pages:
            marked = [
                f"{s} +{extra_by_second[s].breaks}" for s in page.seconds if s in extra_by_second
            ]
            lines.append(
                f"| `{page.file}` | {page.seconds[0]}–{page.seconds[-1]} | "
                f"{' · '.join(marked) or '—'} |"
            )
    return "\n".join(lines) + "\n"


def speech_pages(speech: Speech) -> list[tuple[str, str]]:
    """人声按分钟排成一页页：（文件，内容）。跨分钟的句子归它开始的那一分钟；
    每行以开始时间打头，它的秒编号就是主线格的编号。只写事实，读法在 skill 里。"""
    pages = []
    for minute, group in groupby(speech.sentences, key=_minute):
        lines = [f"# 第 {minute} 分钟的人声", ""]
        lines += [f"- {timestamp(s.start_ms)}–{timestamp(s.end_ms)} {s.text}" for s in group]
        pages.append((speech_file(minute), "\n".join(lines) + "\n"))
    return pages


def _minute(sentence: Sentence) -> int:
    return sentence.start_ms // 60_000


def _audio(video: Video, speech: Speech) -> str:
    if not video.has_audio:
        return "无音轨"
    if not speech.sentences:
        return "有音轨，没有识别出人声"
    return f"有音轨，人声已转写（语言 {speech.language}）"


def _orientation(video: Video) -> str:
    if video.width == video.height:
        return "方形"
    return "竖屏" if video.height > video.width else "横屏"
