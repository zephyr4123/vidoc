"""拼图的当前实现：Pillow 缩图、贴格子、在每格上方的标签栏里写编号。"""

from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

_BACKGROUND = (24, 24, 24)
_LABEL_FG = (255, 255, 255)
_FONT_SIZE = 12
_LINE_H = 15


def label_height(lines: int) -> int:
    """写 lines 行标签需要的标签栏高度。"""
    return lines * _LINE_H + 2


@dataclass(frozen=True)
class Placed:
    image: Path
    x: int
    y: int
    labels: tuple[str, ...]


class ThumbnailCache:
    """同一帧可能出现在多格里（可变帧率时几秒共用一帧），缩图只做一次。"""

    def __init__(self, width: int, height: int) -> None:
        self._size = (width, height)
        self._cache: dict[Path, Image.Image] = {}

    def get(self, path: Path) -> Image.Image:
        if path not in self._cache:
            with Image.open(path) as im:
                im.draft("RGB", (self._size[0] * 2, self._size[1] * 2))  # JPEG 直接按缩小比例解码
                self._cache[path] = im.convert("RGB").resize(self._size, Image.Resampling.LANCZOS)
        return self._cache[path]


def render(
    width: int,
    height: int,
    cell_w: int,
    image_h: int,
    label_h: int,
    placed: list[Placed],
    out: Path,
) -> None:
    """每格：(x, y) 起高 label_h 的标签栏，下面接 cell_w × image_h 的画面。"""
    sheet = Image.new("RGB", (width, height), _BACKGROUND)
    thumbs = ThumbnailCache(cell_w, image_h)
    font = ImageFont.load_default(size=_FONT_SIZE)
    for p in placed:
        sheet.paste(thumbs.get(p.image), (p.x, p.y + label_h))
        if label_h:
            # 先画在一条格宽的栏上再贴：格子再窄，字也只会被截断，不会压到邻格
            strip = Image.new("RGB", (cell_w, label_h), _BACKGROUND)
            draw = ImageDraw.Draw(strip)
            for i, text in enumerate(p.labels):
                draw.text((3, 1 + i * _LINE_H), text, font=font, fill=_LABEL_FG)
            sheet.paste(strip, (p.x, p.y))
    sheet.save(out, quality=90)
