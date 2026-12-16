from pathlib import Path

import pytest

from tests.conftest import MakeVideo
from vidoc.split.probe.contract import UnsupportedInput
from vidoc.split.probe.impl.local_file import probe

_PICTURE = ("-f", "lavfi", "-i", "testsrc2=size=160x120:rate=25:duration=1")


def test_reads_basic_facts_of_an_mp4(plain_mp4: Path) -> None:
    info = probe(plain_mp4, fingerprint="abc")
    assert info.fingerprint == "abc"
    assert info.video.width == 320
    assert info.video.height == 240
    assert info.video.avg_fps == pytest.approx(30)
    assert 2900 <= info.duration_ms <= 3100
    assert info.has_audio


@pytest.mark.parametrize(
    ("name", "encode"),
    [
        ("clip.mov", ("-c:v", "libx264", "-pix_fmt", "yuv420p")),
        ("clip.mkv", ("-c:v", "libx264", "-pix_fmt", "yuv420p")),
        ("clip.webm", ("-c:v", "libvpx-vp9", "-b:v", "200k")),
        (
            "clip.avi",
            (
                "-c:v",
                "mpeg4",
            ),
        ),
        ("clip.gif", ()),
    ],
)
def test_any_local_file_ffmpeg_can_decode_is_accepted(
    make_video: MakeVideo, name: str, encode: tuple[str, ...]
) -> None:
    """不看容器、不看扩展名：FFmpeg 能从里面解出画面就收。"""
    info = probe(make_video(name, *_PICTURE, *encode), fingerprint="x")
    assert (info.video.width, info.video.height) == (160, 120)
    assert 900 <= info.duration_ms <= 1100


def test_duration_missing_from_the_header_is_measured(
    make_video: MakeVideo, tmp_path: Path
) -> None:
    """浏览器录屏的 WebM 常常不写时长：从数据包的时间戳量出来，而不是拒收。"""
    path = make_video("piped.webm", *_PICTURE, "-c:v", "libvpx-vp9", "-b:v", "200k", "-f", "webm",
                      "-cluster_time_limit", "100", "-live", "1")  # fmt: skip
    info = probe(path, fingerprint="x")
    assert 900 <= info.duration_ms <= 1100


def test_video_without_audio_is_fine(make_video: MakeVideo) -> None:
    path = make_video("silent.mp4", *_PICTURE, "-c:v", "libx264", "-pix_fmt", "yuv420p")
    assert not probe(path, fingerprint="x").has_audio


def test_audio_listed_before_the_picture_is_fine(make_video: MakeVideo) -> None:
    """音轨排在第 0 条也照常读：流的序号按全部流数，不是视频流里的第几条。"""
    path = make_video(
        "audio-first.mkv", "-f", "lavfi", "-i", "sine=duration=1", *_PICTURE,
        "-map", "0:a", "-map", "1:v", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
    )  # fmt: skip
    info = probe(path, fingerprint="x")
    assert info.video.index == 1 and info.has_audio


@pytest.mark.parametrize("name", ["early.mp4", "early.mkv", "early.ts"])
def test_duration_runs_on_the_picture_clock(make_video: MakeVideo, name: str) -> None:
    """0:00 是画面的起点，片长也从画面的起点算：声音早开始 0.3 秒，结尾不多出 0.3 秒。"""
    path = make_video(
        name, "-itsoffset", "0.3", "-f", "lavfi", "-i", "testsrc2=size=160x120:rate=25:duration=2",
        "-f", "lavfi", "-i", "sine=duration=2.3",
        "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
    )  # fmt: skip
    assert 1_960 <= probe(path, fingerprint="x").duration_ms <= 2_060


def test_audio_only_file_is_rejected(make_video: MakeVideo) -> None:
    path = make_video("audio.m4a", "-f", "lavfi", "-i", "sine=duration=1", "-c:a", "aac")
    with pytest.raises(UnsupportedInput, match="视频流"):
        probe(path, fingerprint="x")


def test_file_ffmpeg_cannot_decode_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "notes.mp4"
    path.write_text("这不是视频")
    with pytest.raises(UnsupportedInput, match="解不出画面"):
        probe(path, fingerprint="x")


def test_missing_file_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(UnsupportedInput, match="找不到"):
        probe(tmp_path / "nope.mp4", fingerprint="x")
