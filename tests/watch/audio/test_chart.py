"""画声音图：宽度固定 1568 像素（Claude 读图的长边上限），高度有上限（读一张图的成本跟着它）。

字体缓存不写进家目录别处：由 cli 在进程入口设好，见 tests/test_audio.py。
"""

from dataclasses import replace
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from vidoc.timeline.ids import Span
from vidoc.watch.audio.core import (
    Beats,
    Frames,
    Grid,
    Levels,
    Sentence,
    beat_marks,
    loudest,
    row_step,
    rows,
    ticks,
)
from vidoc.watch.audio.impl import chart
from vidoc.watch.audio.impl.chart import CELLS, WIDTH_PX, Plot, draw

# 读一张图约 宽×高/750 token：一分钟的图不超过约 1500
MAX_HEIGHT_PX = 700
# 放大的一段写了拍网格，多一条窄栏写拍的序号：约 1550
MAX_GRID_HEIGHT_PX = 750


def _plot(
    sentences: list[Sentence] | None, picture: bool = False, grid: Grid | None = None
) -> Plot:
    full = [0.01 * (1 + i % 7) for i in range(2_900)] + [0.0] * 100
    rise = [30.0 * (i % 40 == 0) for i in range(3_000)]  # 每 0.4 秒一下
    lv = Levels(
        60_000, full, [p / 2 for p in full], [p / 4 for p in full], [p / 8 for p in full], rise
    )
    # 60 帧/秒，静止时几十字节，每 2.4 秒切一次镜头
    ms = [60_000 + round(i * 1000 / 60) for i in range(29 * 60)]
    frames = Frames(ms, [9_000 if i % 144 == 0 else 50 for i in range(len(ms))])
    window, axis = Span(60_000, 89_000), Span(60_000, 120_000)
    fine = row_step(axis.end_ms - axis.start_ms, CELLS)
    return Plot(
        title="minute 1  1:00–1:28",
        window=window,
        axis=axis,
        lines=rows(lv, window, fine, frames if picture else None),
        step_ms=fine,
        ticks=ticks(axis, 1_000),
        peak=loudest(lv, window),
        sentences=sentences,
        picture=picture,
        tempo_note="tempo candidates: 150.00 BPM from 1:00.00 (0.30)",
        beats=beat_marks(grid, axis, 300) if grid else None,
    )


def _size(path: Path) -> tuple[int, int]:
    with Image.open(path) as image:
        return image.size


def test_chart_is_a_fixed_width_png_of_bounded_height(tmp_path: Path) -> None:
    dest = tmp_path / "audio" / "m0001.png"
    draw(_plot(None), dest)
    width, height = _size(dest)
    assert width == WIDTH_PX and height <= MAX_HEIGHT_PX


def test_speech_adds_a_lane_below(tmp_path: Path) -> None:
    said = [Sentence(1, 61_000, 63_500, "hello"), Sentence(2, 63_600, 64_000, "hi")]
    draw(_plot(None), tmp_path / "plain.png")
    draw(_plot(said), tmp_path / "speech.png")
    (_, plain), (width, height) = _size(tmp_path / "plain.png"), _size(tmp_path / "speech.png")
    assert width == WIDTH_PX and plain < height <= MAX_HEIGHT_PX


def test_picture_change_adds_a_panel_and_everything_stays_in_bounds(tmp_path: Path) -> None:
    said = [Sentence(1, 61_000, 63_500, "hello")]
    draw(_plot(said), tmp_path / "sound.png")
    draw(_plot(said, picture=True), tmp_path / "all.png")
    (_, sound), (width, height) = _size(tmp_path / "sound.png"), _size(tmp_path / "all.png")
    assert width == WIDTH_PX and sound < height <= MAX_HEIGHT_PX


def test_a_grid_adds_a_strip_of_beat_numbers(tmp_path: Path) -> None:
    said = [Sentence(1, 61_000, 63_500, "hello")]
    grid = Grid(Fraction(150), 60_000)
    draw(_plot(said, picture=True), tmp_path / "all.png")
    draw(_plot(said, picture=True, grid=grid), tmp_path / "grid.png")
    (_, all_), (width, height) = _size(tmp_path / "all.png"), _size(tmp_path / "grid.png")
    assert width == WIDTH_PX and all_ < height <= MAX_GRID_HEIGHT_PX


def test_the_beat_strip_sits_above_the_transcript_and_says_when_empty(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """拍号那一栏在转写栏之上；放大的一段短过一拍、一拍都没落进来，栏里写明，不留一条空栏。"""
    drawn: dict[str, Any] = {}

    def keep(name: str, real: Any) -> Any:
        def call(ax: Any, *args: Any) -> None:
            real(ax, *args)
            drawn[name] = ax

        return call

    monkeypatch.setattr(chart, "_beat_numbers", keep("beats", chart._beat_numbers))
    monkeypatch.setattr(chart, "_speech", keep("speech", chart._speech))
    empty = Beats([], [], "beats: 40 BPM, beat 0 at 0:00.00")
    plot = replace(_plot([Sentence(1, 61_000, 63_500, "hello")]), beats=empty)
    draw(plot, tmp_path / "short.png")
    beats, speech = drawn["beats"], drawn["speech"]
    assert speech is speech.figure.axes[-1]
    assert beats.get_position().y0 > speech.get_position().y0
    assert [t.get_text() for t in beats.texts] == ["no beat in this span"]
