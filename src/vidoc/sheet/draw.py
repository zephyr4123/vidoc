"""用 Pillow 画图：贴格子、在每格上方的标签栏里写字，存成 JPEG。"""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

# 缩小成格子用 Lanczos：同样大小下字的边缘更清楚（传给 video.upright）
RESAMPLE = "LANCZOS"

_QUALITY = 90
_BACKGROUND = (24, 24, 24)
_LABEL_FG = (255, 255, 255)
_FONT_SIZE = 12
_LINE_H = 15


def label_height(lines: int) -> int:
    """写 lines 行标签需要的标签栏高度。"""
    return lines * _LINE_H + 2


@dataclass(frozen=True)
class Placed:
    # 已缩到格子画面大小的 RGB
    image: np.ndarray
    # 格子左上角，也就是标签栏的左上角
    x: int
    y: int
    labels: tuple[str, ...]


def render(
    width: int,
    height: int,
    cell_w: int,
    label_h: int,
    placed: list[Placed],
    out: Path,
) -> None:
    """每格：(x, y) 起高 label_h 的标签栏，下面接画面。"""
    sheet = Image.new("RGB", (width, height), _BACKGROUND)
    font = ImageFont.load_default(size=_FONT_SIZE)
    for p in placed:
        sheet.paste(Image.fromarray(p.image), (p.x, p.y + label_h))
        if label_h:
            # 先画在一条格宽的栏上再贴：格子再窄，字也只会被截断，不会压到邻格
            strip = Image.new("RGB", (cell_w, label_h), _BACKGROUND)
            draw = ImageDraw.Draw(strip)
            for i, text in enumerate(p.labels):
                draw.text((3, 1 + i * _LINE_H), text, font=font, fill=_LABEL_FG)
            sheet.paste(strip, (p.x, p.y))
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out, quality=_QUALITY)


def save(image: np.ndarray, out: Path) -> None:
    """存一张不加标签的画面：取帧的原尺寸画面。"""
    out.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(image).save(out, quality=_QUALITY)
