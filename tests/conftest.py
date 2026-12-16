"""测试用的小视频：现场用 ffmpeg 生成，只用来验证代码行为，不用来评估切分效果。"""

import shutil
import subprocess
import wave
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pytest

from vidoc.split.probe import step as probe_step
from vidoc.split.sound import contract as sound_contract
from vidoc.split.sound import step as sound_step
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
def silent_mp4(make_video: MakeVideo) -> Path:
    """2 秒、没有音轨的 MP4。"""
    return make_video(
        "silent.mp4",
        "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=30:duration=2",
        "-c:v", "libx264", "-pix_fmt", "yuv420p",
    )  # fmt: skip


@pytest.fixture(autouse=True, scope="session")
def chart_cache(tmp_path_factory: pytest.TempPathFactory) -> Iterator[None]:
    """画图的字体缓存放进测试的临时目录：直接画图的测试不经过 cli（cli 把它设到 ~/.vidoc 里），
    不能让 matplotlib 写进开发者真实的家目录。"""
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("MPLCONFIGDIR", str(tmp_path_factory.mktemp("matplotlib")))
        yield


def write_track(path: Path, samples: np.ndarray) -> Path:
    """写一条和 split/sound 导出的一样的音轨（22050 Hz、单声道、16 位）。samples 取 -1 到 1。"""
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sound_contract.RATE)
        w.writeframes((samples * 32767).astype("<i2").tobytes())
    return path


def export_track(video: Path, work: Path) -> sound_contract.Sound:
    """像 vidoc audio 一样先取材、再导出对齐画面的音轨。"""
    (work / ".state").mkdir(parents=True)
    probe_step.run(video, "fp", work)
    return sound_step.run(work, video)


@pytest.fixture
def vidoc_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """一个隔离的 vidoc 家目录，测试不碰真实的 ~/.vidoc/。"""
    home = tmp_path / "vidoc-home"
    monkeypatch.setenv("VIDOC_HOME", str(home))
    return home


def beat_cells(table: str) -> dict[str, str]:
    """声音表里每行的"拍"一格（没有拍为空），按行首的时间。拍列在"起"（和"画"）之后；空格读不出
    位置，所以按列数取。"""
    head, *body = table.split("```text\n")[1].split("```")[0].splitlines()
    assert head.split()[-1] == "拍", head
    skip = len(head.split()) - 1
    cells = {}
    for line in body:
        time, *rest = line.split()
        beat = [x for x in rest[skip - 1 :] if "█" not in x]
        cells[time] = beat[0] if beat else ""
    return cells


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
    # 每次听了多少个采样（16 kHz）
    heard_samples: list[int] = field(default_factory=list)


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
        fake.heard_samples.append(samples.size)
        return fake.language, list(fake.lines)

    monkeypatch.setattr(whisper_cpp, "ensure_model", ensure_model)
    monkeypatch.setattr(whisper_cpp, "recognize", recognize)
    return fake
