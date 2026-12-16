"""声音图表这一步：每分钟一张图和一张逐秒表，放大一段，转写过就叠上人声；只动自己的文件。"""

from pathlib import Path

import pytest

from tests.conftest import MakeVideo, export_track
from vidoc import contract_io
from vidoc.split.sound import contract as sound_contract
from vidoc.timeline.ids import Span
from vidoc.watch.audio import contract as out
from vidoc.watch.audio import step as audio_step

# 1.0 秒处一下轻的、2.5 秒处一下响的，各 30 毫秒
CLICKS = (
    "aevalsrc=0.2*between(t\\,1\\,1.03)*sin(2*PI*1000*t)"
    "+0.9*between(t\\,2.5\\,2.53)*sin(2*PI*1000*t):s=44100:d=3"
)


@pytest.fixture
def work(make_video: MakeVideo, tmp_path: Path) -> Path:
    video = make_video(
        "clicks.mp4",
        "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=30:duration=3",
        "-f", "lavfi", "-i", CLICKS,
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
    )  # fmt: skip
    work = tmp_path / "work"
    export_track(video, work)
    return work


def _rows(table: str) -> dict[str, list[str]]:
    body = table.split("```text\n")[1].split("```")[0].splitlines()[1:]
    return {line.split()[0]: line.split()[1:6] for line in body if not line.startswith(" ")}


def test_each_minute_gets_a_chart_and_a_table(work: Path) -> None:
    audio = audio_step.run(work)
    (minute,) = audio.minutes
    assert (minute.chart, minute.table) == ("audio/m0000.png", "audio/m0000.md")
    assert abs(minute.loudest_ms - 2_500) <= 20
    table = (work / minute.table).read_text(encoding="utf-8")
    rows = _rows(table)
    assert list(rows) == ["0:00", "0:01", "0:02"]
    peaks = {k: int(v[1]) for k, v in rows.items()}
    assert peaks["0:02"] > peaks["0:01"] > peaks["0:00"]
    assert "人声：未转写。" in table
    assert (work / minute.chart).stat().st_size > 0
    assert contract_io.read(work / out.FILE, out.Audio) == audio


def test_a_zoom_finds_the_hit_to_the_hundredth(work: Path) -> None:
    (zoomed,) = audio_step.zoom(work, [Span(2_400, 2_700)])
    assert zoomed.chart == work / "audio" / "r00002400-00002700.png"
    assert zoomed.table == work / "audio" / "r00002400-00002700.md"
    assert zoomed.step_ms == 10
    rows = _rows(zoomed.table.read_text(encoding="utf-8"))
    assert max(rows, key=lambda k: int(rows[k][1])) in ("0:02.50", "0:02.51")


def test_a_zoom_is_widened_to_whole_rows(work: Path) -> None:
    """放大的一段向外对齐到行距：每一行管自己的格子，文件名、表头和打印的起止是同一段。"""
    (zoomed,) = audio_step.zoom(work, [Span(2_455, 2_605)])
    assert zoomed.window == Span(2_450, 2_610) and zoomed.step_ms == 10
    assert zoomed.table.name == "r00002450-00002610.md"
    assert zoomed.table.read_text(encoding="utf-8").startswith("# 0:02.45..0:02.61 的声音\n")


def test_rerun_redraws_every_chart_but_keeps_the_track(work: Path) -> None:
    """重画时上一次的图表（每分钟的、放大的）都清掉：放大的可能写着旧的人声状态。"""
    audio_step.zoom(work, [Span(1_000, 2_000)])
    stale = work / "audio" / "m0007.md"
    stale.write_text("上次留下的", encoding="utf-8")
    audio_step.run(work)
    assert sorted(p.name for p in (work / "audio").iterdir()) == [
        "m0000.md", "m0000.png", "track.wav",
    ]  # fmt: skip
    assert (work / sound_contract.TRACK).exists()
