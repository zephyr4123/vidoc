"""还原的当前实现：PyAV 解码原视频、Pillow 画栏头、numpy 算 SSIM、PyAV 自带的 x264 编码对比视频。"""

from collections.abc import Iterator
from fractions import Fraction
from pathlib import Path
from types import TracebackType
from typing import Self

import av
import numpy as np
from PIL import Image, ImageDraw, ImageFont

PANEL_LONG_EDGE = 640
HEADER = 30
_GRAY = np.array([0.299, 0.587, 0.114], np.float32)


def panel_size(width: int, height: int) -> tuple[int, int]:
    scale = PANEL_LONG_EDGE / max(width, height)
    return round(width * scale / 2) * 2, round(height * scale / 2) * 2


def decode(path: Path, stream_index: int) -> Iterator[tuple[int, int, av.VideoFrame]]:
    """(帧号, 毫秒, 帧)；帧号和毫秒的算法与取帧一致，预滚帧跳过。"""
    with av.open(str(path)) as container:
        stream = container.streams[stream_index]
        if not isinstance(stream, av.VideoStream):
            raise ValueError(f"流 {stream_index} 不是视频流")
        stream.codec_context.thread_type = "AUTO"
        start = stream.start_time or 0
        for index, frame in enumerate(container.decode(stream)):
            if frame.pts is None:
                raise ValueError(f"第 {index} 帧没有时间戳，无法定位")
            ms = round(float((frame.pts - start) * stream.time_base) * 1000)
            if ms >= 0:
                yield index, ms, frame


def frame_panel(frame: av.VideoFrame, rotation: int, size: tuple[int, int]) -> np.ndarray:
    w, h = size
    if rotation % 180:
        w, h = h, w
    arr = frame.reformat(width=w, height=h, format="rgb24", interpolation="AREA").to_ndarray()
    return np.ascontiguousarray(np.rot90(arr, k=rotation // 90)) if rotation else arr


def image_panel(image: Image.Image, size: tuple[int, int]) -> np.ndarray:
    return np.asarray(image.convert("RGB").resize(size, Image.Resampling.BICUBIC))


def load(path: Path) -> Image.Image:
    with Image.open(path) as im:
        return im.convert("RGB")


def ssim(a: np.ndarray, b: np.ndarray) -> float:
    """灰度、缩小 4 倍、7x7 方窗的 SSIM。"""
    ga, gb = _small_gray(a), _small_gray(b)
    c1, c2 = (0.01 * 255) ** 2, (0.03 * 255) ** 2
    ma, mb = _box(ga), _box(gb)
    va, vb = _box(ga * ga) - ma * ma, _box(gb * gb) - mb * mb
    cov = _box(ga * gb) - ma * mb
    s = ((2 * ma * mb + c1) * (2 * cov + c2)) / ((ma * ma + mb * mb + c1) * (va + vb + c2))
    return float(s.mean())


def _small_gray(x: np.ndarray) -> np.ndarray:
    g = x.astype(np.float32) @ _GRAY
    h, w = g.shape[0] // 4 * 4, g.shape[1] // 4 * 4
    return g[:h, :w].reshape(h // 4, 4, w // 4, 4).mean(axis=(1, 3))


def _box(x: np.ndarray, k: int = 7) -> np.ndarray:
    p = np.pad(x, ((k // 2 + 1, k // 2), (k // 2 + 1, k // 2)), mode="edge")
    c = p.cumsum(0).cumsum(1)
    out: np.ndarray = (c[k:, k:] - c[:-k, k:] - c[k:, :-k] + c[:-k, :-k]) / (k * k)
    return out


class Composer:
    """把几栏拼成一帧，每栏上方写一行说明。"""

    def __init__(self, panel: tuple[int, int], columns: int) -> None:
        self._panel = panel
        self._columns = columns
        self._font = ImageFont.load_default(size=15)

    @property
    def size(self) -> tuple[int, int]:
        return self._panel[0] * self._columns, self._panel[1] + HEADER

    def compose(self, panels: list[np.ndarray], headers: list[str]) -> np.ndarray:
        strip = Image.new("RGB", (self.size[0], HEADER), (16, 16, 16))
        draw = ImageDraw.Draw(strip)
        for i, text in enumerate(headers):
            draw.text((i * self._panel[0] + 6, 7), text, font=self._font, fill=(235, 235, 235))
        return np.vstack([np.asarray(strip), np.hstack(panels)])


class Writer:
    """按原视频的时间戳写对比视频，可变帧率也保持原节奏。"""

    def __init__(self, path: Path, size: tuple[int, int], fps: float) -> None:
        self._container = av.open(str(path), "w")
        stream = self._container.add_stream("libx264", rate=max(1, round(fps)))
        ctx = stream.codec_context
        ctx.width, ctx.height = size
        ctx.pix_fmt = "yuv420p"
        ctx.time_base = Fraction(1, 1000)
        ctx.options = {"crf": "20", "preset": "veryfast"}
        stream.time_base = Fraction(1, 1000)
        self._stream = stream
        self._last_pts = -1

    def write(self, rgb: np.ndarray, ms: int) -> None:
        frame = av.VideoFrame.from_ndarray(rgb, format="rgb24")
        self._last_pts = max(ms, self._last_pts + 1)
        frame.pts = self._last_pts
        frame.time_base = Fraction(1, 1000)
        self._container.mux(self._stream.encode(frame))

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self, exc: type[BaseException] | None, value: BaseException | None, tb: TracebackType | None
    ) -> None:
        if exc is None:
            self._container.mux(self._stream.encode(None))
        self._container.close()


def save(rgb: np.ndarray, path: Path) -> None:
    Image.fromarray(rgb).save(path, quality=90)
