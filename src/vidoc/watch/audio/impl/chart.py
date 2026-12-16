"""画声音图：matplotlib（存成 PNG，不弹窗口）。只在画图时才加载，prepare、frame 不受它拖累；
字体缓存的位置由命令入口设好（MPLCONFIGDIR）。

几栏共用一条横轴（视频时间）：响度，低、中、高三个频段，起音，转写过再加一栏转写。纵轴固定（分贝
-60 到 0 dBFS，起音 0 到 60 dB），每分钟、每个视频之间能直接比。图上只用英文和数字，不依赖本机
有没有中文字体。
配色按 dataviz 的默认色板：系列色只给图形，文字一律用文字墨色，网格是发丝线。
"""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from vidoc.timeline.ids import Span, timestamp
from vidoc.watch.audio.core import (
    HIGH_HZ,
    LOW_HZ,
    RISE_SHOWN_TO_DB,
    SHOWN_FROM_DB,
    Row,
    Sentence,
    Ticks,
)

if TYPE_CHECKING:  # 只给类型检查用：运行时等到画图才加载 matplotlib
    from matplotlib.axes import Axes

NAME = "matplotlib"
DPI = 100
# Claude 读图的长边上限：一分钟的图每秒约 25 像素
WIDTH_PX = 1_568
# 画图的细格不超过这么多：一分钟约 50 毫秒一格，比图上每像素略粗
CELLS = 1_200
# 左边留给纵轴的数，右边留给最后一个时间标签（如 1:00）的后半截
LEFT_PX, RIGHT_PX = 64, 40
SURFACE, PAGE = "#ffffff", "#f9f9f9"
INK, INK_2 = "#191919", "#666666"
GRID, AXIS = "#e7e7e7", "#c2c2c2"
SPEECH = "#b6d5f8"


@dataclass(frozen=True)
class Panel:
    name: str
    # 画 Row 的哪一列
    column: str
    color: str
    # 纵轴的范围，固定不变：超出的截在边上
    low: float
    high: float
    # 高度（英寸）
    inches: float


# 默认色板的蓝、橙、青、紫、绿
PANELS = (
    Panel("loudness (loudest 10 ms)", "peak_db", "#257de0", SHOWN_FROM_DB, 0, 0.85),
    Panel(f"low ~<{LOW_HZ} Hz", "low_db", "#f47230", SHOWN_FROM_DB, 0, 0.85),
    Panel(f"mid ~{LOW_HZ}-{HIGH_HZ} Hz", "mid_db", "#00b894", SHOWN_FROM_DB, 0, 0.85),
    Panel(f"high ~>{HIGH_HZ} Hz", "high_db", "#6a4ce2", SHOWN_FROM_DB, 0, 0.85),
    Panel("onset: dB the bands rose (strongest 10 ms)", "rise_db", "#008a17", 0, RISE_SHOWN_TO_DB,
          0.7),
)  # fmt: skip
# 转写一栏的高度、栏间距和上下留白（英寸）；每栏的名字写在它上方的间隙里，不压在数据上
SPEECH_IN, GAP_IN, TOP_IN, BOTTOM_IN = 0.45, 0.26, 0.6, 0.4


@dataclass(frozen=True)
class Plot:
    title: str
    # 有数据的一段；axis 是横轴的范围（一分钟的图总是 60 秒宽，每秒的像素一样）
    window: Span
    axis: Span
    # 画图用的细格（一分钟约 50 毫秒一格）
    lines: Sequence[Row]
    step_ms: int
    ticks: Ticks
    peak: tuple[int, float]
    # 没转写过是 None；转写过但这一段没人说话是空列表
    sentences: Sequence[Sentence] | None
    # 节拍候选（英文的一句），写在起音栏的标题后面；放大的一段没有
    tempo: str | None


def draw(plot: Plot, dest: Path) -> None:
    from matplotlib.figure import Figure

    heights = [p.inches for p in PANELS] + ([SPEECH_IN] if plot.sentences is not None else [])
    fig_h = TOP_IN + BOTTOM_IN + sum(heights) + GAP_IN * (len(heights) - 1)
    fig = Figure(figsize=(WIDTH_PX / DPI, fig_h), dpi=DPI, facecolor=SURFACE)
    axes = fig.subplots(
        len(heights), 1, sharex=True, gridspec_kw={
            "height_ratios": heights, "left": LEFT_PX / WIDTH_PX, "right": 1 - RIGHT_PX / WIDTH_PX,
            "top": 1 - TOP_IN / fig_h, "bottom": BOTTOM_IN / fig_h,
            "hspace": GAP_IN / (sum(heights) / len(heights)),
        },
    )  # fmt: skip
    xs = [r.start_ms / 1000 for r in plot.lines] + [plot.window.end_ms / 1000]
    for ax, panel in zip(axes, PANELS, strict=False):
        ys = [min(panel.high, max(panel.low, getattr(r, panel.column))) for r in plot.lines]
        ys.append(ys[-1])
        ax.fill_between(xs, ys, panel.low, step="post", color=panel.color, alpha=0.18, linewidth=0)
        ax.step(xs, ys, where="post", color=panel.color, linewidth=1.0)
        ax.set_ylim(panel.low, panel.high)
        third = (panel.high - panel.low) / 3
        ax.set_yticks([panel.low + i * third for i in range(4)])
        for i in (1, 2):
            ax.axhline(panel.low + i * third, color=GRID, linewidth=0.72, zorder=0)
        notes = plot.tempo if panel.column == "rise_db" and plot.tempo else ""
        _frame(ax, plot, f"{panel.name}   {notes}".rstrip())
    _peak(axes[0], plot)
    if plot.sentences is not None:
        _speech(axes[-1], plot, plot.sentences)
    for ax in axes[:-1]:
        ax.tick_params(labelbottom=False)
    bottom = axes[-1]
    bottom.set_xticks([ms / 1000 for ms in plot.ticks.major])
    bottom.set_xticklabels(plot.ticks.labels)
    bottom.set_xlim(plot.axis.start_ms / 1000, plot.axis.end_ms / 1000)
    fig.text(LEFT_PX / WIDTH_PX, 1 - 0.2 / fig_h, plot.title, color=INK, fontsize=12, va="center")
    fig.text(
        1 - RIGHT_PX / WIDTH_PX, 1 - 0.2 / fig_h,
        f"dBFS (RMS)   each step {plot.step_ms} ms: loudness = loudest 10 ms, bands = mean, "
        "onset = strongest 10 ms",
        color=INK_2, fontsize=9, va="center", ha="right",
    )  # fmt: skip
    dest.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(dest, dpi=DPI, facecolor=SURFACE)


def _frame(ax: "Axes", plot: Plot, name: str) -> None:
    """每一格一条发丝线（一分钟就是每秒一条），标签处稍深；片尾之后涂浅灰。"""
    for ms in plot.ticks.minor:
        ax.axvline(ms / 1000, color=GRID, linewidth=0.72, zorder=0)
    for ms in plot.ticks.major:
        ax.axvline(ms / 1000, color=AXIS, linewidth=0.72, zorder=0)
    if plot.window.end_ms < plot.axis.end_ms:
        ax.axvspan(plot.window.end_ms / 1000, plot.axis.end_ms / 1000, color=PAGE, zorder=0)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(AXIS)
    ax.tick_params(colors=INK_2, labelsize=9, length=3)
    ax.set_facecolor(SURFACE)
    ax.set_title(name, loc="left", color=INK_2, fontsize=9, pad=3)


def _peak(ax: "Axes", plot: Plot) -> None:
    """只标一处数：最响的那 10 毫秒。"""
    ms, db = plot.peak
    x, y = ms / 1000, max(SHOWN_FROM_DB, db)
    ax.plot([x], [y], marker="o", markersize=5, color=INK, zorder=3)
    right = (x - plot.axis.start_ms / 1000) < 0.8 * (plot.axis.end_ms - plot.axis.start_ms) / 1000
    ax.annotate(
        f"loudest {timestamp(ms)}  {round(db)} dB", (x, y), xytext=(6 if right else -6, -2),
        textcoords="offset points", ha="left" if right else "right", va="top", color=INK,
        fontsize=9,
    )  # fmt: skip
    if plot.window.end_ms < plot.axis.end_ms:
        # 写在片尾之后那块空白的底部：那里没有数据，也不会和顶上最响的标注撞在一起
        ax.text(
            plot.window.end_ms / 1000, SHOWN_FROM_DB + 2, f" end {timestamp(plot.window.end_ms)}",
            color=INK_2, fontsize=9, va="bottom", ha="left",
        )  # fmt: skip


def _speech(ax: "Axes", plot: Plot, sentences: Sequence[Sentence]) -> None:
    """每句一段横条，标着全片的序号，和表里一致；序号单双分两行，相邻的短句不会叠在一起。"""
    for s in sentences:
        lane = (s.n - 1) % 2
        a = max(s.start_ms, plot.axis.start_ms) / 1000
        b = min(s.end_ms, plot.window.end_ms) / 1000
        ax.barh(lane, b - a, left=a, height=0.7, color=SPEECH, linewidth=0)
        ax.text(a, lane, f" [{s.n}]", color=INK, fontsize=9, va="center", ha="left")
    if not sentences:
        ax.text(0.004, 0.5, "nothing transcribed here", transform=ax.transAxes, color=INK_2,
                fontsize=9, va="center")  # fmt: skip
    ax.set_ylim(-0.6, 1.6)
    ax.set_yticks([])
    ax.invert_yaxis()
    _frame(ax, plot, "transcript (approx.)")
