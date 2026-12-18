"""排版：多少格、每格多大、放在哪。只做数学，不碰图片。

模型读图有尺寸上限，超过会被缩小。排版的目标是在上限之内让每格尽量大。
"""

import math
from dataclasses import dataclass

# 一格的边长不足这个值就没有意义了：再多的帧也不再缩
_MIN_CELL = 16
# 格与格之间横竖都留这么宽的背景色：画面本身是分屏、拼贴时，片子里的分隔线和格子的边界分不开
# （第一轮横评里，四宫格的片子一行 6 帧被读成了 12 列）；标签栏也因此贴着它下面那一格
GAP = 4


@dataclass(frozen=True)
class Limits:
    max_edge: int
    max_pixels: int


# Claude 读图的上限：长边超过 1568 或面积超过约 115 万像素的图会被缩小。
# 排版按它来，图才不会被再缩一遍；这是唯一跟模型有关的排版参数
LIMITS = Limits(max_edge=1568, max_pixels=1_150_000)


@dataclass(frozen=True)
class Layout:
    """一格 = 上方的标签栏（高 label_h）+ 下方的画面；标签不压在画面上。格与格之间隔 GAP。"""

    cols: int
    rows: int
    cell_w: int
    cell_h: int
    label_h: int = 0

    @property
    def image_h(self) -> int:
        return self.cell_h - self.label_h

    @property
    def width(self) -> int:
        return self.cols * self.cell_w + (self.cols - 1) * GAP

    @property
    def height(self) -> int:
        return self.rows * self.cell_h + (self.rows - 1) * GAP

    def fits(self, limits: Limits) -> bool:
        return (
            self.width <= limits.max_edge
            and self.height <= limits.max_edge
            and self.width * self.height <= limits.max_pixels
        )


def fit(
    n: int, aspect: float, limits: Limits, max_cell_w: int | None = None, label_h: int = 0
) -> Layout:
    """n 格、画面高宽比 aspect，在上限之内取每格最大的排法。

    max_cell_w 限制每格不超过这个宽度；label_h 是每格画面上方标签栏的高度。
    """
    if n < 1:
        raise ValueError(f"格数必须为正：{n}")
    if aspect <= 0:
        raise ValueError(f"高宽比必须为正：{aspect}")
    best: Layout | None = None
    for cols in range(1, n + 1):
        rows = math.ceil(n / cols)
        w = min(
            (limits.max_edge - (cols - 1) * GAP) / cols,
            (limits.max_edge - (rows - 1) * GAP) / (rows * aspect),
            math.sqrt(limits.max_pixels / (cols * rows * aspect)),
        )
        if max_cell_w is not None:
            w = min(w, max_cell_w)
        layout = _sized(cols, rows, max(_MIN_CELL, math.floor(w)), aspect, label_h)
        # 上面的估算没算标签栏，面积也没算空隙，这里逐像素收到上限之内
        while layout.cell_w > _MIN_CELL and not layout.fits(limits):
            layout = _sized(cols, rows, layout.cell_w - 1, aspect, label_h)
        if best is None or _better(layout, best, n):
            best = layout
    assert best is not None
    return best


def paginate(
    n: int, aspect: float, limits: Limits, cell_w: int, label_h: int = 0
) -> tuple[int, Layout]:
    """n 格按固定格宽排，一张放不下就分成几张：页数取最少，每页格数平均。

    返回每页最多几格，以及满页的排版。画面极端瘦长、一格都放不下 cell_w 时，
    格宽退到单格能放下的最大值。
    """
    width = min(cell_w, fit(1, aspect, limits, label_h=label_h).cell_w)
    for pages in range(1, n + 1):
        per = math.ceil(n / pages)
        layout = fit(per, aspect, limits, max_cell_w=width, label_h=label_h)
        if layout.cell_w >= width:
            return per, layout
    raise AssertionError("一页一格总能放下")


def _sized(cols: int, rows: int, cell_w: int, aspect: float, label_h: int) -> Layout:
    return Layout(cols, rows, cell_w, max(_MIN_CELL, round(cell_w * aspect)) + label_h, label_h)


def _better(a: Layout, b: Layout, n: int) -> bool:
    # 格子越大越好；一样大时空格越少越好；再一样时整张图越接近方形越好（不出瘦长条）
    if a.cell_w != b.cell_w:
        return a.cell_w > b.cell_w
    empty_a, empty_b = a.cols * a.rows - n, b.cols * b.rows - n
    if empty_a != empty_b:
        return empty_a < empty_b
    return abs(a.width - a.height) < abs(b.width - b.height)


def positions(layout: Layout, n: int) -> list[tuple[int, int]]:
    """前 n 格左上角坐标，按行排。"""
    if n > layout.cols * layout.rows:
        raise ValueError(f"{n} 格放不进 {layout.cols}x{layout.rows}")
    return [
        ((i % layout.cols) * (layout.cell_w + GAP), (i // layout.cols) * (layout.cell_h + GAP))
        for i in range(n)
    ]
