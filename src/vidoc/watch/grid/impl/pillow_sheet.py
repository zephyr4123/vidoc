"""拼图的当前实现：Pillow 缩图、贴格子、在格子左上角标编号。"""

from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

_BACKGROUND = (24, 24, 24)
_LABEL_BG = (0, 0, 0, 170)
_LABEL_FG = (255, 255, 255, 255)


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
    width: int, height: int, cell_w: int, cell_h: int, placed: list[Placed], out: Path
) -> None:
    sheet = Image.new("RGB", (width, height), _BACKGROUND)
    thumbs = ThumbnailCache(cell_w, cell_h)
    font = ImageFont.load_default(size=max(9, cell_w // 9))
    overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    for p in placed:
        sheet.paste(thumbs.get(p.image), (p.x, p.y))
        ty = p.y + 1
        for text in p.labels:
            _, _, right, bottom = draw.textbbox((p.x + 3, ty), text, font=font)
            draw.rectangle((p.x, ty - 1, right + 3, bottom + 1), fill=_LABEL_BG)
            draw.text((p.x + 3, ty), text, font=font, fill=_LABEL_FG)
            ty = round(bottom) + 2
    sheet = Image.alpha_composite(sheet.convert("RGBA"), overlay).convert("RGB")
    sheet.save(out, quality=90)
