"""声音图表这一步：每分钟一张图和一张逐秒表，放大一段，写上节拍候选，转写过就叠上转写，取过帧就叠上
画面变化；只动自己的文件。"""

import re
from fractions import Fraction
from pathlib import Path

import pytest
from PIL import Image

from tests.conftest import MakeVideo, export_track
from vidoc import contract_io
from vidoc.split.frames import contract as frames_contract
from vidoc.split.sound import contract as sound_contract
from vidoc.timeline.ids import Span
from vidoc.views import Views
from vidoc.watch.audio import contract as out
from vidoc.watch.audio import step as audio_step
from vidoc.watch.audio.core import Grid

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
    assert "转写：未做。画面变化：没有（逐秒浏览 vidoc browse 时逐帧记下，之后叠进图表）。" in table
    assert "节拍候选：不到 10 秒，不估。" in table
    assert audio.tempo is None  # 全片也不到 10 秒
    assert (work / minute.chart).stat().st_size > 0
    assert contract_io.read(work / out.FILE, out.Audio) == audio


def test_taken_frames_add_the_picture_change(work: Path) -> None:
    """取帧时逐帧量的新增信息：30 帧/秒，2 秒处切了一下。"""
    ms = [round(i * 1000 / 30) for i in range(90)]
    info = frames_contract.Info(meter="x264", ms=ms, info=[60 if t != 2_000 else 9_000 for t in ms])
    contract_io.write(work / frames_contract.INFO_FILE, info)
    (minute,) = audio_step.run(work).minutes
    table = (work / minute.table).read_text(encoding="utf-8")
    assert "画面变化：已叠进图表（每帧新增的信息，字节）。" in table
    body = table.split("```text\n")[1].split("```")[0].splitlines()
    assert body[0].split()[-1] == "画"
    assert [line.split()[7] for line in body[1:]] == ["60", "60", "9000"]


def test_a_zoom_finds_the_hit_to_the_hundredth(work: Path) -> None:
    (zoomed,) = audio_step.zoom(work, [Span(2_400, 2_700)], None, Views(work, "测试"))
    assert zoomed.chart == work / "audio" / "r00002400-00002700.png"
    assert zoomed.table == work / "audio" / "r00002400-00002700.md"
    assert zoomed.step_ms == 10
    text = zoomed.table.read_text(encoding="utf-8")
    rows = _rows(text)
    assert max(rows, key=lambda k: int(rows[k][1])) in ("0:02.50", "0:02.51")
    assert "节拍" not in text  # 放大的一段太短，节拍只在每分钟的表里估


def test_a_minute_with_a_beat_names_its_tempo(make_video: MakeVideo, tmp_path: Path) -> None:
    """12 秒、120 BPM 的点击（第一下在 0.25 秒）：从视频一路算到表头的节拍候选。从数字静音突然
    起声，起音可能早一格（见 test_bands），第 0 拍容 10 毫秒。"""
    video = make_video(
        "beat.mp4", "-f", "lavfi", "-i", "testsrc2=size=160x120:rate=30:duration=12",
        "-f", "lavfi", "-i",
        "aevalsrc=0.9*lt(mod(t-0.25\\,0.5)\\,0.01)*sin(2*PI*1000*t):s=44100:d=12",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
    )  # fmt: skip
    work = tmp_path / "beat"
    export_track(video, work)
    audio = audio_step.run(work)
    # 全片的候选按全片的起音估：一分钟以内和这一分钟的一样
    assert any(abs(t.bpm - 120) < 0.1 for t in audio.tempo or [])
    (minute,) = audio.minutes
    line = next(x for x in (work / minute.table).read_text("utf-8").splitlines() if "节拍" in x)
    found = [(float(b), t) for b, t in re.findall(r"(\d+\.\d\d) BPM，第 0 拍 (\S+)，", line)]
    assert any(abs(bpm - 120) < 0.1 and first in ("0:00.24", "0:00.25") for bpm, first in found), (
        line
    )


def test_a_zoom_is_widened_to_whole_rows(work: Path) -> None:
    """放大的一段向外对齐到行距：每一行管自己的格子，文件名、表头和打印的起止是同一段。"""
    (zoomed,) = audio_step.zoom(work, [Span(2_455, 2_605)], None, Views(work, "测试"))
    assert zoomed.window == Span(2_450, 2_610) and zoomed.step_ms == 10
    assert zoomed.table.name == "r00002450-00002610.md"
    assert zoomed.table.read_text(encoding="utf-8").startswith("# 0:02.45..0:02.61 的声音\n")


def test_rerun_redraws_every_chart_but_keeps_the_track(work: Path) -> None:
    """重画时上一次的图表（每分钟的、放大的）都清掉：放大的可能写着旧的转写状态。"""
    audio_step.zoom(work, [Span(1_000, 2_000)], None, Views(work, "测试"))
    stale = work / "audio" / "m0007.md"
    stale.write_text("上次留下的", encoding="utf-8")
    audio_step.run(work)
    assert sorted(p.name for p in (work / "audio").iterdir()) == [
        "m0000.md", "m0000.png", "track.wav",
    ]  # fmt: skip
    assert (work / sound_contract.TRACK).exists()


def test_each_grid_gets_its_own_zoom(work: Path) -> None:
    """同一段换一张网格、不标网格，各存一份，不互相覆盖：两个候选分开标，都还在。标了网格的图多一条
    写拍号的窄栏。"""
    span = [Span(0, 3_000)]
    (bare,) = audio_step.zoom(work, span, None, Views(work, "测试"))
    (slow,) = audio_step.zoom(work, span, Grid(Fraction(120), 250), Views(work, "测试"))
    (fast,) = audio_step.zoom(work, span, Grid(Fraction("112.81"), 401), Views(work, "测试"))
    assert [z.chart.name for z in (bare, slow, fast)] == [
        "r00000000-00003000.png",
        "r00000000-00003000_g120-250.png",
        "r00000000-00003000_g112.81-401.png",
    ]
    assert all(z.chart.exists() and z.table.exists() for z in (bare, slow, fast))
    with Image.open(bare.chart) as b, Image.open(slow.chart) as s:
        assert b.width == s.width and b.height < s.height
