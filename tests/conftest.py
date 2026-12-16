"""测试用的小视频：现场用 ffmpeg 生成，只用来验证代码行为，不用来评估切分效果。"""

import shutil
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pytest

from vidoc.split.speech.contract import SpeechUnavailable
from vidoc.split.speech.core import Line
from vidoc.split.speech.impl import whisper_cpp

MakeVideo = Callable[..., Path]


@pytest.fixture
def make_video(tmp_path: Path) -> MakeVideo:
    if shutil.which("ffmpeg") is None:
        pytest.skip("本机没有 ffmpeg，无法生成测试视频")

    def make(name: str, *args: str) -> Path:
        out = tmp_path / name
        cmd = ["ffmpeg", "-v", "error", "-y", *args, str(out)]
        subprocess.run(cmd, check=True)
        return out

    return make


@pytest.fixture
def plain_mp4(make_video: MakeVideo) -> Path:
    """3 秒、30 帧、带音轨的普通 MP4。"""
    return make_video(
        "plain.mp4",
        "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=30:duration=3",
        "-f", "lavfi", "-i", "sine=frequency=440:duration=3",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest",
    )  # fmt: skip


@pytest.fixture
def vidoc_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """一个隔离的 vidoc 家目录，测试不碰真实的 ~/.vidoc/。"""
    home = tmp_path / "vidoc-home"
    monkeypatch.setenv("VIDOC_HOME", str(home))
    return home


def only_video(home: Path) -> Path:
    """家目录里唯一一个视频的产物目录。"""
    dirs = sorted((home / "videos").iterdir())
    assert len(dirs) == 1, dirs
    return dirs[0]


@dataclass
class FakeWhisper:
    """测试里替代真的 Whisper：不联网、不下模型，有声音就"听到"固定的几句话。

    真模型的识别在 tests/split/speech/test_whisper_real.py 里测，真实视频上的效果用全局命令实测。
    """

    language: str | None = "en"
    lines: list[Line] = field(
        default_factory=lambda: [Line(0, 1_000, "hello from the fake whisper")]
    )
    # 设了就模拟模型准备失败（如断网），值是失败原因
    unavailable: str | None = None
    models_asked: int = 0
    recognized: int = 0


@pytest.fixture(autouse=True)
def fake_whisper(monkeypatch: pytest.MonkeyPatch) -> FakeWhisper:
    fake = FakeWhisper()

    def ensure_model(models: Path) -> Path:
        fake.models_asked += 1
        if fake.unavailable:
            raise SpeechUnavailable(fake.unavailable)
        return models / whisper_cpp.MODEL_FILE

    def recognize(samples: np.ndarray, model: Path) -> tuple[str | None, list[Line]]:
        fake.recognized += 1
        return fake.language, list(fake.lines)

    monkeypatch.setattr(whisper_cpp, "ensure_model", ensure_model)
    monkeypatch.setattr(whisper_cpp, "recognize", recognize)
    return fake
