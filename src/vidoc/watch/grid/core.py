"""拼图排版：多少格、每格多大、放在哪。只做数学，不碰图片。

模型看图按像素面积计 token，超过上限的图会被缩小。排版的目标是在上限之内让每格尽量大。
"""

import math
from dataclasses import dataclass

# 一格的边长不足这个值就没有意义了：再多的帧也不再缩
_MIN_CELL = 16


@dataclass(frozen=True)
class Limits:
    max_edge: int
    max_pixels: int


@dataclass(frozen=True)
class Layout:
    """一格 = 上方的标签栏（高 label_h）+ 下方的画面；标签不压在画面上。"""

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
        return self.cols * self.cell_w

    @property
    def height(self) -> int:
        return self.rows * self.cell_h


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
            limits.max_edge / cols,
            limits.max_edge / (rows * aspect),
            math.sqrt(limits.max_pixels / (cols * rows * aspect)),
        )
        if max_cell_w is not None:
            w = min(w, max_cell_w)
        cell_w = max(_MIN_CELL, math.floor(w))
        cell_h = max(_MIN_CELL, round(cell_w * aspect)) + label_h
        # 上面的估算没算标签栏，这里逐像素收到上限之内
        while cell_w > _MIN_CELL and (
            rows * cell_h > limits.max_edge or cols * cell_w * rows * cell_h > limits.max_pixels
        ):
            cell_w -= 1
            cell_h = max(_MIN_CELL, round(cell_w * aspect)) + label_h
        layout = Layout(cols, rows, cell_w, cell_h, label_h)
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
        ((i % layout.cols) * layout.cell_w, (i // layout.cols) * layout.cell_h) for i in range(n)
    ]


def tokens(width: int, height: int) -> int:
    """按 Claude 文档的估算：token ≈ 宽 × 高 ÷ 750。"""
    return math.ceil(width * height / 750)
