"""地图的排版：把视频概况、读法和每分钟有哪些图写成一份简短的 Markdown。

渐进式披露：地图（几百字）→ 主线图（看懂主线）→ 补充图（某一秒里怎么变的）→ 原视频（细节）。
每一层都写明下一层在哪。只排文字，不碰文件。
"""

from dataclasses import dataclass
from itertools import groupby

from vidoc.timeline.ids import timestamp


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
    tokens: int


@dataclass(frozen=True)
class ExtraSheet:
    file: str
    minute: int
    second: str
    breaks: int
    tokens: int


def render(
    video: Video, mains: list[MainSheet], extras: list[ExtraSheet], sheets_file: str, base: str
) -> str:
    """sheets_file：每格精确时间所在的文件（相对视频目录），细节那一层要用。
    base：视频目录的绝对路径。产物在 ~/.vidoc/ 里而 agent 的工作目录在别处，
    开头写明它，地图里其余的相对路径才找得到。
    """
    lines = [
        f"# {video.name}",
        "",
        f"本目录：`{base}/`，下面的路径都相对它。",
        "",
        f"{timestamp(video.duration_ms)} · {video.width}×{video.height} {_orientation(video)}"
        f" · {video.fps:g} 帧/秒 · {'有音轨（尚未转写）' if video.has_audio else '无音轨'}",
        "",
        f"主线图 {len(mains)} 张约 {_sum(mains)} token；"
        f"补充图 {len(extras)} 张约 {_sum(extras)} token",
        "",
        "## 怎么读",
        "",
        "1. **主线**：按顺序看 `main/` 的主线图。一格一秒，格子上方是秒的编号"
        "（`0:05` 指第 5 秒）。看完主线就知道视频讲了什么。"
        "主线格是这一秒结束那一刻的画面，可能停在转场或数字滚动的中途；"
        "数字、文字如果看着像在变，以补充图或下一秒里停稳的画面为准。",
        "2. **补充**：编号带 `+N` 的秒，这一秒里画面还变过 N 次。想知道怎么变的，"
        "打开这一秒的补充图：`0:05` → `extra/m0000/s05.jpg`。"
        "格子按时间先后排，标的是断点编号和精确时间（`0:05-1 0:05.20`）。",
        "3. **细节**：这些都是缩略图，只负责看懂主线和大致轮廓，小字看不清。"
        f"要看清某一刻，从原视频取那一刻的画面：`{video.path}`；"
        f"每格的精确时间在 `{sheets_file}`。",
    ]
    extra_by_second = {e.second: e for e in extras}
    for minute, group in groupby(mains, key=lambda m: m.minute):
        pages = list(group)
        own = [e for e in extras if e.minute == minute]
        cost = f"主线图 {len(pages)} 张约 {_sum(pages)} token；"
        if own:
            folder = own[0].file.rsplit("/", 1)[0]
            cost += f"补充图 {len(own)} 张约 {_sum(own)} token，在 `{folder}/`"
        else:
            cost += "没有补充图"
        lines += [
            "",
            f"## 第 {minute} 分钟（{pages[0].seconds[0]}–{pages[-1].seconds[-1]}）",
            "",
            cost,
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


def _orientation(video: Video) -> str:
    if video.width == video.height:
        return "方形"
    return "竖屏" if video.height > video.width else "横屏"


def _sum(sheets: list[MainSheet] | list[ExtraSheet]) -> int:
    return sum(s.tokens for s in sheets)
