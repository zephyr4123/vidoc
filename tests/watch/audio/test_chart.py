"""画声音图：尺寸固定（宽 1568 像素），字体缓存写进给定的目录，不写进家目录别处。"""

from pathlib import Path

from PIL import Image

from vidoc.watch.audio.core import Levels, Sentence, Window, loudest, rows, step, ticks
from vidoc.watch.audio.impl.chart import Plot, draw


def _plot(sentences: list[Sentence] | None) -> Plot:
    full = [0.01 * (1 + i % 7) for i in range(2_900)] + [0.0] * 100
    lv = Levels(60_000, full, [p / 2 for p in full], [p / 4 for p in full], [p / 8 for p in full])
    window, axis = Window(60_000, 89_000), Window(60_000, 120_000)
    fine = step(axis.end_ms - axis.start_ms, 1_200)
    return Plot(
        "minute 1  1:00-1:28", window, axis, rows(lv, window, fine), fine, ticks(axis),
        loudest(lv, window), sentences,
    )  # fmt: skip


def test_chart_is_a_fixed_width_png_and_caches_fonts_where_told(tmp_path: Path) -> None:
    dest, cache = tmp_path / "audio" / "m0001.png", tmp_path / "mpl"
    draw(_plot(None), dest, cache)
    with Image.open(dest) as image:
        assert image.size == (1_568, 578)
    assert any(cache.iterdir())


def test_speech_adds_a_lane_below(tmp_path: Path) -> None:
    said = [Sentence(1, 61_000, 63_500, "hello"), Sentence(2, 63_600, 64_000, "hi")]
    draw(_plot(said), tmp_path / "m.png", tmp_path / "mpl")
    with Image.open(tmp_path / "m.png") as image:
        assert image.size == (1_568, 649)
