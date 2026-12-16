"""端到端：带音轨的视频经命令行转写，人声按分钟写进 speech/，地图每分钟一行指过去。

识别用 conftest 的 FakeWhisper（不联网、不下模型）；
真模型的识别见 tests/split/speech/test_whisper_real.py。
"""

import json
import re
from pathlib import Path

import pytest

from tests.conftest import FakeWhisper, MakeVideo, only_video
from vidoc.cli import main
from vidoc.split.speech.core import Line


@pytest.fixture
def silent_mp4(make_video: MakeVideo) -> Path:
    return make_video(
        "silent.mp4",
        "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=30:duration=2",
        "-c:v", "libx264", "-pix_fmt", "yuv420p",
    )  # fmt: skip


def test_speech_is_written_by_minute_and_the_map_points_there(
    plain_mp4: Path, vidoc_home: Path, fake_whisper: FakeWhisper
) -> None:
    fake_whisper.language = "zh"
    fake_whisper.lines = [Line(200, 1_400, "第一句"), Line(1_500, 2_600, "第二句")]
    assert main(["prepare", str(plain_mp4)]) == 0
    work = only_video(vidoc_home)

    speech = json.loads((work / ".state" / "speech.json").read_text(encoding="utf-8"))
    assert speech["language"] == "zh"
    assert [s["text"] for s in speech["sentences"]] == ["第一句", "第二句"]
    page = (work / "speech" / "m0000.md").read_text(encoding="utf-8")
    assert page.startswith("# 第 0 分钟的人声\n")
    assert re.search(r"^- 0:00\.\d\d–0:01\.\d\d 第一句$", page, re.MULTILINE), page
    readme = (work / "README.md").read_text(encoding="utf-8")
    assert "有音轨，人声已转写（语言 zh）" in readme
    assert "人声 2 句，在 `speech/m0000.md`" in readme


def test_video_without_audio_needs_no_model(
    silent_mp4: Path, vidoc_home: Path, fake_whisper: FakeWhisper
) -> None:
    assert main(["prepare", str(silent_mp4)]) == 0
    work = only_video(vidoc_home)
    assert fake_whisper.models_asked == 0 and fake_whisper.heard == 0
    assert not (work / "speech").exists()
    speech = json.loads((work / ".state" / "speech.json").read_text(encoding="utf-8"))
    assert speech["language"] is None and speech["sentences"] == []
    assert "无音轨" in (work / "README.md").read_text(encoding="utf-8")


def test_audio_without_speech_is_said_plainly(
    plain_mp4: Path, vidoc_home: Path, fake_whisper: FakeWhisper
) -> None:
    fake_whisper.lines = []
    assert main(["prepare", str(plain_mp4)]) == 0
    work = only_video(vidoc_home)
    assert "有音轨，没有识别出人声" in (work / "README.md").read_text(encoding="utf-8")
    assert not (work / "speech").exists()


def test_changing_the_budget_does_not_transcribe_again(
    plain_mp4: Path, vidoc_home: Path, fake_whisper: FakeWhisper
) -> None:
    assert main(["prepare", str(plain_mp4)]) == 0
    stray = only_video(vidoc_home) / "speech" / "m0009.md"
    stray.write_text("上一次留下的", encoding="utf-8")
    assert main(["prepare", str(plain_mp4), "--budget", "1000"]) == 0
    assert fake_whisper.heard == 1
    assert not stray.exists()  # 地图重写时整个 speech/ 重建，不留上次的文件


def test_model_unavailable_stops_with_code_4_and_keeps_the_pictures(
    plain_mp4: Path,
    vidoc_home: Path,
    fake_whisper: FakeWhisper,
    capsys: pytest.CaptureFixture[str],
) -> None:
    fake_whisper.unavailable = "下载转写模型失败：网络不通"
    assert main(["prepare", str(plain_mp4)]) == 4
    assert "下载转写模型失败：网络不通" in capsys.readouterr().err
    work = only_video(vidoc_home)
    assert list((work / "main").glob("*.jpg"))
    assert not (work / "README.md").exists()

    fake_whisper.unavailable = None
    assert main(["prepare", str(plain_mp4)]) == 0
    assert (work / "README.md").exists()
