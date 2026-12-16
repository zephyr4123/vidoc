"""画声音图：尺寸固定（宽 1568 像素），字体缓存写进给定的目录，不写进家目录别处。"""

import os
import subprocess
import sys
from pathlib import Path

from PIL import Image

from vidoc.timeline.ids import Span
from vidoc.watch.audio.core import Levels, Sentence, loudest, rows, step, ticks
from vidoc.watch.audio.impl.chart import Plot, draw


def _plot(sentences: list[Sentence] | None) -> Plot:
    full = [0.01 * (1 + i % 7) for i in range(2_900)] + [0.0] * 100
    lv = Levels(60_000, full, [p / 2 for p in full], [p / 4 for p in full], [p / 8 for p in full])
    window, axis = Span(60_000, 89_000), Span(60_000, 120_000)
    fine = step(axis.end_ms - axis.start_ms, 1_200)
    return Plot(
        "minute 1  1:00-1:28", window, axis, rows(lv, window, fine), fine, ticks(axis),
        loudest(lv, window), sentences,
    )  # fmt: skip


def test_chart_is_a_fixed_width_png(tmp_path: Path) -> None:
    dest = tmp_path / "audio" / "m0001.png"
    draw(_plot(None), dest, tmp_path / "mpl")
    with Image.open(dest) as image:
        assert image.size == (1_568, 578)


def test_font_cache_goes_where_told_not_into_home(tmp_path: Path) -> None:
    """matplotlib 只在进程里第一次加载时读缓存位置，所以在全新的进程里画一张来验证。"""
    home, cache = tmp_path / "home", tmp_path / "mpl"
    home.mkdir()
    env = {k: v for k, v in os.environ.items() if k not in ("MPLCONFIGDIR", "XDG_CACHE_HOME")}
    script = (
        "import sys; from pathlib import Path; sys.path.insert(0, sys.argv[3]);"
        "from tests.watch.audio.test_chart import _plot;"
        "from vidoc.watch.audio.impl.chart import draw;"
        "draw(_plot(None), Path(sys.argv[1]), Path(sys.argv[2]))"
    )
    root = Path(__file__).parents[3]
    subprocess.run(
        [sys.executable, "-c", script, str(tmp_path / "m.png"), str(cache), str(root)],
        env={**env, "HOME": str(home)}, check=True, capture_output=True,
    )  # fmt: skip
    assert any(cache.iterdir())
    assert list(home.iterdir()) == []


def test_speech_adds_a_lane_below(tmp_path: Path) -> None:
    said = [Sentence(1, 61_000, 63_500, "hello"), Sentence(2, 63_600, 64_000, "hi")]
    draw(_plot(said), tmp_path / "m.png", tmp_path / "mpl")
    with Image.open(tmp_path / "m.png") as image:
        assert image.size == (1_568, 649)
