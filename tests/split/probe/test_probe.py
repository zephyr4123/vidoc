from pathlib import Path

import pytest

from tests.conftest import MakeVideo
from vidoc.split.probe.contract import UnsupportedInput
from vidoc.split.probe.impl.local_mp4 import probe


def test_reads_basic_facts_of_an_mp4(plain_mp4: Path) -> None:
    info = probe(plain_mp4, fingerprint="abc")
    assert info.fingerprint == "abc"
    assert info.video.width == 320
    assert info.video.height == 240
    assert info.video.avg_fps == pytest.approx(30)
    assert 2900 <= info.duration_ms <= 3100
    assert info.has_audio


def test_video_without_audio_is_fine(make_video: MakeVideo) -> None:
    path = make_video(
        "silent.mp4", "-f", "lavfi", "-i", "testsrc2=size=160x120:rate=25:duration=1",
        "-c:v", "libx264", "-pix_fmt", "yuv420p",
    )  # fmt: skip
    assert not probe(path, fingerprint="x").has_audio


def test_audio_only_mp4_is_rejected(make_video: MakeVideo) -> None:
    path = make_video("audio.mp4", "-f", "lavfi", "-i", "sine=duration=1", "-c:a", "aac")
    with pytest.raises(UnsupportedInput, match="视频流"):
        probe(path, fingerprint="x")


def test_mov_is_rejected_even_when_named_mp4(make_video: MakeVideo) -> None:
    path = make_video(
        "fake.mp4", "-f", "lavfi", "-i", "testsrc2=size=160x120:rate=25:duration=1",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-f", "mov",
    )  # fmt: skip
    with pytest.raises(UnsupportedInput, match="MP4"):
        probe(path, fingerprint="x")


def test_non_video_file_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "notes.mp4"
    path.write_text("这不是视频")
    with pytest.raises(UnsupportedInput, match="MP4"):
        probe(path, fingerprint="x")


def test_missing_file_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(UnsupportedInput, match="找不到"):
        probe(tmp_path / "nope.mp4", fingerprint="x")
