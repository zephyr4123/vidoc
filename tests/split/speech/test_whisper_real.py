"""真模型识别：本机有 Whisper 模型才跑（VIDOC_TEST_WHISPER_MODEL 指向模型文件），
语音用 macOS 的 say 现场合成，不用假数据。平时的测试里识别是假的（见 conftest），这里补上真的。
走真实的路径：视频先经取材、声音两步导出对齐的音轨，再从音轨识别。
"""

import os
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from tests.conftest import MakeVideo, export_track
from vidoc.split.speech.impl.pyav_mono import load
from vidoc.split.speech.impl.whisper_cpp import SAMPLE_RATE, transcribe
from vidoc.timeline.ids import Span

MODEL = os.environ.get("VIDOC_TEST_WHISPER_MODEL")
pytestmark = pytest.mark.skipif(
    not MODEL or shutil.which("say") is None,
    reason="要设 VIDOC_TEST_WHISPER_MODEL 指向 Whisper 模型，并且本机有 say",
)


def _spoken(make_video: MakeVideo, tmp_path: Path, voice: str, text: str) -> np.ndarray:
    speech = tmp_path / "speech.aiff"
    subprocess.run(["say", "-v", voice, "-o", str(speech), text], check=True)
    video = make_video(
        "spoken.mp4",
        "-f", "lavfi", "-i", "color=c=gray:s=320x240:r=30:d=6", "-i", str(speech),
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
    )  # fmt: skip
    work = tmp_path / "work"
    sound = export_track(video, work)
    whole = Span(0, round(sound.samples * 1000 / sound.rate))
    return load(work / sound.track, whole, SAMPLE_RATE)[0]


def test_real_whisper_hears_mandarin(make_video: MakeVideo, tmp_path: Path) -> None:
    samples = _spoken(
        make_video, tmp_path, "Eddy (Chinese (China mainland))", "今天天气很好，我们去公园散步。"
    )
    language, lines = transcribe(samples, None, Path(str(MODEL)))
    said = "".join(line.text for line in lines)
    assert language == "zh"
    assert "天气" in said and "公园" in said, said
    assert 0 <= lines[0].start_ms < 1_500 and lines[-1].end_ms <= 6_000


def test_real_whisper_hears_english(make_video: MakeVideo, tmp_path: Path) -> None:
    samples = _spoken(
        make_video, tmp_path, "Albert", "The weather is nice today, let us walk in the park."
    )
    language, lines = transcribe(samples, None, Path(str(MODEL)))
    said = " ".join(line.text for line in lines).lower()
    assert language == "en"
    assert "weather" in said and "park" in said, said
