"""这个视频有哪几层、已经有了哪些：地图、vidoc info、命令输出的末尾共用这一份，几处说法一致。

能力表是静态的：每一层叫什么、哪条命令出、给什么、按片长估要多久。清单是磁盘上实际有的，由外壳
读出来。两样拼出"已有""还没有"：只写事实和代价，不写该跑哪一个，由 agent 自己权衡。
只排文字，不碰文件。
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Cost:
    """一种做法按片长估的耗时。"""

    # 一层有几种做法时写上是哪种（如"whisper 本地"），只有一种为空
    how: str
    # 片长每分钟约要几秒
    per_minute: float
    # 代价以外要知道的事（如音频要上传）
    note: str = ""
    # 转写的哪个引擎（--engine 的名字）
    engine: str | None = None
    # 耗时跟解码的帧数走：per_minute 是 FRAMES_PER_SECOND 的画面每分钟要几秒，按帧率折算
    by_frames: bool = False


@dataclass(frozen=True)
class Layer:
    name: str
    command: str
    gives: str
    costs: tuple[Cost, ...]
    # 留下的记录读不了时，什么时候按新版重写
    again: str = "再跑一次时按新版重写"


# 耗时是 2026-12-16 在开发机上量的，换台机器会不同，只当量级看。52 分钟的课：第一次看声音（导出
# 音轨、画图）约 31 秒，whisper 转写 1 分 36 秒；豆包是 40 分钟的纪录片 191–225 秒（含排队）。
# 逐秒浏览要解码、量整片的每一帧，耗时跟帧数和画面复杂度走（2026-12-18 量）：40 分钟、29.99 帧/秒的
# 纪录片 1 分 40 秒，1:54、60 帧/秒的宣传片 6 秒，折成 30 帧/秒每分钟各约 2.5、1.5 秒
FRAMES_PER_SECOND = 30
BROWSE = Layer(
    "逐秒浏览", "vidoc browse",
    "整片每一秒的画面和变化：主线图、补充图，和这份地图最后的逐秒表",
    (Cost("", 2.0, by_frames=True),),
)  # fmt: skip
CHARTS = Layer(
    "声音图表", "vidoc audio",
    "每分钟一张声音图和一张逐秒表，全片和每分钟的节拍候选",
    (Cost("", 0.6),),
)  # fmt: skip
SPEECH = Layer(
    "转写", "vidoc speech",
    "带时间的句子（含歌词）",
    (
        Cost("whisper 本地", 1.84, engine="whisper"),
        Cost("豆包云端", 5.0, "音频要上传", engine="doubao"),
    ),
    # 转写按请求一份一份存：只有同样的请求（引擎、语言、时间段）才覆盖那一份
    "同样的请求再跑一次时重转",
)  # fmt: skip


@dataclass(frozen=True)
class Browsed:
    mains: int
    extras: int
    budget: int
    # 主线图和补充图占的字节
    size: int


@dataclass(frozen=True)
class Charted:
    minutes: int
    # 第一分钟的图（相对视频目录）
    first: str
    # 放大过的段数
    zooms: int
    # 图和表占的字节，不含音轨
    size: int


@dataclass(frozen=True)
class Said:
    """一份转写。"""

    # 全文（相对视频目录）；旧版留下的整片转写没有存档、没有单独的全文，为空
    file: str | None
    # 用的引擎（带模型或服务）
    engine: str
    language: str | None
    sentences: int


@dataclass(frozen=True)
class Have:
    """磁盘上实际有的。"""

    browsed: Browsed | None
    # 有逐帧的画面变化（逐秒浏览时记下）：声音图表叠它
    picture_changes: bool
    charts: Charted | None
    # 导出的音轨占的字节；还没导出为空
    track: int | None
    # 读得了的转写
    transcripts: tuple[Said, ...]
    # 声音图表上叠的整片转写，是 transcripts 里的一份：画图时叠上的才算，之后才转写的要等重画
    overlaid: Said | None
    details: int
    # 细节占的字节
    detail_size: int
    # 留下的记录是旧版 vidoc 的格式、读不了，这一层又没有读得了的：这条命令照常做，那一层再跑时
    # 按新版重写。一层只在已有、读不了、还没有其中一种里，由清单一处定下
    stale: tuple[Layer, ...] = ()
    # 存下的句子读不了的那几份转写的全文（相对视频目录）：有读得了的，转写就算已有，这几份是细节
    stale_transcripts: tuple[str, ...] = ()


@dataclass(frozen=True)
class Shape:
    """看这个视频能有哪几层、各要多久：片长、画面的帧率、有没有音轨。"""

    duration_ms: int
    # 画面的平均帧率；没有画面（音频文件）为空
    fps: float | None
    sound: bool

    @property
    def picture(self) -> bool:
        return self.fps is not None


def listed(have: Have) -> list[str]:
    """地图里"已有"的一节，一层一行：放在哪、用什么参数或引擎、占多大。"""
    lines = ["- 基本信息：上面几行"]
    if b := have.browsed:
        lines.append(
            f"- 逐秒浏览：主线图 {b.mains} 张、补充图 {b.extras} 张（`main/`、`extra/`，"
            f"预算 {b.budget}，{megabytes(b.size)}），逐秒的表在最后"
        )
    if c := have.charts:
        zoomed = f"；放大过 {c.zooms} 段（`audio/r…`）" if c.zooms else ""
        lines.append(
            f"- 声音图表：每分钟一张图和一张逐秒表，共 {c.minutes} 分钟（`{c.first}` 起，"
            f"{megabytes(c.size)}）{zoomed}"
        )
    if have.track is not None:
        lines.append(f"- 音轨：`audio/track.wav`，声音图表和转写都从它来，{megabytes(have.track)}")
    if have.transcripts:
        said = "；".join(_said(s) for s in have.transcripts)
        if have.stale_transcripts:
            said += f"；读不了的旧版：{_files(have.stale_transcripts)}（{_remade(SPEECH)}）"
        lines.append(f"- 转写：{said}")
    if (o := have.overlaid) is not None:
        lines.append(f"- 声音图表叠的转写：{f'`{o.file}`' if o.file else '旧版留下的整片转写'}")
    if have.details:
        lines.append(f"- 细节：`detail/` 里 {have.details} 张，{megabytes(have.detail_size)}")
    return lines


def unreadable(have: Have) -> list[str]:
    """地图里"读不了的旧版记录"一节，一层一行，和 vidoc info、list 那一行同一种说法；转写再列出
    是哪几份。"""
    lines = []
    for layer in have.stale:
        files = have.stale_transcripts if layer is SPEECH else ()
        lines.append(f"- {layer.name}{f'：{_files(files)}' if files else ''}（{_remade(layer)}）")
    return lines


def wanting(shape: Shape, have: Have) -> list[str]:
    """地图里"还没有"的一节，一层一行：哪条命令出、要多久、能给什么。"""
    return [f"- {offer(layer, shape)}：{layer.gives}" for layer in _gaps(shape, have)]


def summary(shape: Shape, have: Have) -> list[str]:
    """已有、读不了的旧版记录、还没有，各一行，没有的那种不写：vidoc info 和第一次碰这个视频时的
    那一块用。一层只在其中一种里，和地图同一份清单。"""
    lines = kept(have)
    if gaps := _gaps(shape, have):
        lines.append("还没有：" + "；".join(offer(layer, shape) for layer in gaps))
    return lines


def kept(have: Have) -> list[str]:
    """已有、读不了的旧版记录（有才写）：vidoc list 只要这两种。"""
    short = ["基本信息"]
    if have.browsed:
        short.append("逐秒浏览")
    if have.charts:
        short.append("声音图表")
    if have.transcripts:
        short.append(f"转写 {len(have.transcripts)} 份")
    if have.details:
        short.append(f"细节 {have.details} 张")
    lines = [f"已有：{'、'.join(short)}"]
    if have.stale:
        stale = "；".join(f"{layer.name}（{_remade(layer)}）" for layer in have.stale)
        lines.append(f"读不了的旧版记录：{stale}")
    return lines


def _remade(layer: Layer) -> str:
    return f"{layer.command} {layer.again}"


def _files(files: tuple[str, ...]) -> str:
    return "、".join(f"`{f}`" for f in files)


def status(command: str, shape: Shape, have: Have) -> str | None:
    """命令输出里的状态，最多一行：只提会让这条命令的结果更丰富、又还没有的那几层。现在只有
    声音图表有：转写过整片，表里多出句子；逐秒浏览过，多出画面变化列。"""
    if command != "audio":
        return None
    gaps = []
    if have.overlaid is None and SPEECH not in have.stale:
        gaps.append(f"{offer(SPEECH, shape)}，表里会多出句子")
    if shape.picture and not have.picture_changes:
        gaps.append(f"{offer(BROWSE, shape)}，表里会多出画面变化列")
    return "还没有：" + "；".join(gaps) if gaps else None


def offer(layer: Layer, shape: Shape) -> str:
    """一层的名字、命令和估的耗时，如"逐秒浏览 vidoc browse（约 3 分钟）"：按片长估，逐秒浏览再按
    帧率折算。"""
    costs = " · ".join(
        f"{c.how}{about(_seconds(c, shape))}{f'，{c.note}' if c.note else ''}" for c in layer.costs
    )
    return f"{layer.name} {layer.command}（{costs}）"


def _seconds(cost: Cost, shape: Shape) -> float:
    seconds = cost.per_minute * shape.duration_ms / 60_000
    if cost.by_frames and shape.fps is not None:
        seconds *= shape.fps / FRAMES_PER_SECOND
    return seconds


def about(seconds: float) -> str:
    """估的耗时写成量级：不到 1 分钟按 10 秒取整，再长按半分钟取整。"""
    if seconds < 10:
        return "不到 10 秒"
    tens = round(seconds / 10) * 10
    if tens < 60:
        return f"约 {tens} 秒"
    return f"约 {round(seconds / 30) / 2:g} 分钟"


def _gaps(shape: Shape, have: Have) -> list[Layer]:
    """这个视频能有、还没有的层；没有画面就没有逐秒浏览，没有音轨就没有声音图表和转写。"""
    gaps = []
    if shape.picture and not have.browsed:
        gaps.append(BROWSE)
    if shape.sound and not have.charts:
        gaps.append(CHARTS)
    if shape.sound and not have.transcripts:
        gaps.append(SPEECH)
    return [layer for layer in gaps if layer not in have.stale]


def _said(s: Said) -> str:
    language = f"，语言 {s.language}" if s.language else ""
    facts = f"{s.engine}{language}，{s.sentences} 句"
    return f"`{s.file}`（{facts}）" if s.file else f"整片，{facts}；旧版留下的，没有单独的全文"


def megabytes(size: int) -> str:
    """字节数写成 MB，十进制：和码率同一个口径（1 MB = 1,000,000 字节），地图、命令输出都用它。"""
    return f"{size / 1_000_000:.1f} MB"
