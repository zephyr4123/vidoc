"""声音图表这一步：每分钟一张图和一张逐秒表，放大一段，转写过就叠上人声；只动自己的文件。"""

from pathlib import Path

import pytest

from tests.conftest import MakeVideo
from vidoc import contract_io
from vidoc.split.probe import step as probe_step
from vidoc.split.sound import contract as sound_contract
from vidoc.split.sound import step as sound_step
from vidoc.split.speech import contract as speech_contract
from vidoc.watch.audio import contract as out
from vidoc.watch.audio import step as audio_step
from vidoc.watch.audio.core import Window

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
    (work / ".state").mkdir(parents=True)
    probe_step.run(video, "fp", work)
    sound_step.run(work)
    return work


def _rows(table: str) -> dict[str, list[str]]:
    body = table.split("```text\n")[1].split("```")[0].splitlines()[1:]
    return {line.split()[0]: line.split()[1:6] for line in body if not line.startswith(" ")}


def test_each_minute_gets_a_chart_and_a_table(work: Path, tmp_path: Path) -> None:
    audio = audio_step.run(work, tmp_path / "mpl")
    (minute,) = audio.minutes
    assert (minute.chart, minute.table) == ("audio/m0000.png", "audio/m0000.md")
    assert abs(minute.loudest_ms - 2_500) <= 20
    assert audio.speech is None
    table = (work / minute.table).read_text(encoding="utf-8")
    rows = _rows(table)
    assert list(rows) == ["0:00", "0:01", "0:02"]
    peaks = {k: int(v[1]) for k, v in rows.items()}
    assert peaks["0:02"] > peaks["0:01"] > peaks["0:00"]
    assert "人声：未转写。" in table
    assert (work / minute.chart).stat().st_size > 0
    assert contract_io.read(work / out.FILE, out.Audio) == audio


def test_a_zoom_finds_the_hit_to_the_hundredth(work: Path, tmp_path: Path) -> None:
    (zoomed,) = audio_step.zoom(work, [Window(2_400, 2_700)], tmp_path / "mpl")
    assert zoomed.chart == work / "audio" / "r00002400-00002700.png"
    assert zoomed.table == work / "audio" / "r00002400-00002700.md"
    assert zoomed.step_ms == 10
    rows = _rows(zoomed.table.read_text(encoding="utf-8"))
    assert max(rows, key=lambda k: int(rows[k][1])) in ("0:02.50", "0:02.51")


def test_transcribed_speech_is_laid_over_the_same_timeline(work: Path, tmp_path: Path) -> None:
    speech = speech_contract.Speech(
        engine="whisper.cpp ggml-small.bin",
        language="zh",
        sentences=[speech_contract.Sentence(start_ms=1_200, end_ms=2_400, text="你好")],
    )
    contract_io.write(work / speech_contract.FILE, speech)
    audio = audio_step.run(work, tmp_path / "mpl")
    assert audio.speech == out.Speech(engine=speech.engine, language="zh", sentences=1)
    table = (work / "audio" / "m0000.md").read_text(encoding="utf-8")
    assert "[1] 0:01–0:02 你好" in table


def test_rerun_replaces_only_its_own_files(work: Path, tmp_path: Path) -> None:
    stale = work / "audio" / "m0007.md"
    stale.parent.mkdir(exist_ok=True)
    stale.write_text("上次留下的", encoding="utf-8")
    audio_step.run(work, tmp_path / "mpl")
    assert not stale.exists()
    assert (work / sound_contract.TRACK).exists()
