"""测试用的小视频：现场用 ffmpeg 生成，只用来验证代码行为，不用来评估切分效果。"""

import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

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
