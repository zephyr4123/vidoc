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


def test_reads_the_technical_facts_from_the_headers(plain_mp4: Path) -> None:
    """编码、档次、像素格式、码率、音轨都是容器和流头里的字段：取材时一次读全。"""
    info = probe(plain_mp4, fingerprint="x")
    v = info.video
    assert info.container == "QuickTime / MOV"
    assert (v.codec, v.profile, v.pixel_format, v.bit_depth) == ("h264", "High", "yuv420p", 8)
    assert v.bit_rate and v.bit_rate > 0
    assert (v.transfer, v.primaries) == (None, None)  # 没标就是空，不猜
    [track] = info.audio
    assert (track.codec, track.profile, track.rate, track.channels) == ("aac", "LC", 44_100, 1)
    assert track.layout == "mono" and track.language is None  # und 不算语言
    assert info.sound_index == track.index and info.subtitles == []


def test_ten_bit_hdr_and_its_colour_tags_are_recorded(make_video: MakeVideo) -> None:
    path = make_video(
        "hlg.mp4", *_PICTURE, "-c:v", "libx264", "-pix_fmt", "yuv420p10le", "-vf",
        "setparams=color_trc=arib-std-b67:color_primaries=bt2020:colorspace=bt2020nc:range=tv",
    )  # fmt: skip
    v = probe(path, fingerprint="x").video
    assert (v.profile, v.pixel_format, v.bit_depth) == ("High 10", "yuv420p10le", 10)
    assert (v.color_range, v.transfer, v.primaries) == ("limited", "ARIB_STD_B67", "BT2020")


def test_full_range_is_recorded(make_video: MakeVideo) -> None:
    path = make_video("full.mp4", *_PICTURE, "-c:v", "libx264", "-pix_fmt", "yuvj420p")
    assert probe(path, fingerprint="x").video.color_range == "full"


def test_every_audio_track_and_subtitle_is_listed(make_video: MakeVideo, tmp_path: Path) -> None:
    """有几条音轨都列出来，标出 vidoc 用的那条（标了默认的，和播放器一样）；内嵌字幕也列出来。"""
    srt = tmp_path / "subs.srt"
    srt.write_text("1\n00:00:00,000 --> 00:00:00,800\nhello\n", encoding="utf-8")
    path = make_video(
        "tracks.mkv", *_PICTURE, "-f", "lavfi", "-i", "sine=duration=1",
        "-f", "lavfi", "-i", "sine=duration=1:sample_rate=48000", "-i", str(srt),
        "-map", "0:v", "-map", "1:a", "-map", "2:a", "-map", "3:s",
        "-disposition:a:0", "0", "-disposition:a:1", "default",
        "-metadata:s:a:1", "language=jpn", "-metadata:s:s:0", "language=eng",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-ac:a:1", "2", "-c:s", "srt",
    )  # fmt: skip
    info = probe(path, fingerprint="x")
    assert [(a.index, a.rate, a.channels, a.language) for a in info.audio] == [
        (1, 44_100, 1, None),
        (2, 48_000, 2, "jpn"),
    ]
    assert info.sound_index == 2
    # 记编码名（和 ffprobe 的 codec_name 一样）：MKV 里的 SRT 是 subrip，不是解码器名 srt
    assert [(s.codec, s.language) for s in info.subtitles] == [("subrip", "eng")]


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
    info = probe(path, fingerprint="x")
    assert not info.has_audio and info.audio == [] and info.sound_index is None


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
