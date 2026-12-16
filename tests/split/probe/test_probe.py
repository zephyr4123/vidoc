from pathlib import Path

import pytest

from tests.conftest import MakeVideo
from vidoc.split.probe.contract import UnsupportedInput
from vidoc.split.probe.impl.local_file import mov_family, probe

_PICTURE = ("-f", "lavfi", "-i", "testsrc2=size=160x120:rate=25:duration=1")


def test_reads_basic_facts_of_an_mp4(plain_mp4: Path) -> None:
    info = probe(plain_mp4, fingerprint="abc")
    assert info.fingerprint == "abc"
    assert info.picture().width == 320
    assert info.picture().height == 240
    assert info.picture().avg_fps == pytest.approx(30)
    assert 2900 <= info.duration_ms <= 3100
    assert info.has_audio


def test_reads_the_technical_facts_from_the_headers(plain_mp4: Path) -> None:
    """编码、档次、像素格式、码率、音轨都是容器和流头里的字段：取材时一次读全。"""
    info = probe(plain_mp4, fingerprint="x")
    v = info.picture()
    assert info.container == "MP4"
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
    v = probe(path, fingerprint="x").picture()
    assert (v.profile, v.pixel_format, v.bit_depth) == ("High 10", "yuv420p10le", 10)
    assert (v.color_range, v.transfer, v.primaries) == ("limited", "ARIB_STD_B67", "BT2020")


def test_full_range_is_recorded(make_video: MakeVideo) -> None:
    path = make_video("full.mp4", *_PICTURE, "-c:v", "libx264", "-pix_fmt", "yuvj420p")
    assert probe(path, fingerprint="x").picture().color_range == "full"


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
    assert (info.picture().width, info.picture().height) == (160, 120)
    assert 900 <= info.duration_ms <= 1100


@pytest.mark.parametrize(
    ("name", "args", "named"),
    [
        ("clip.mov", (*_PICTURE, "-c:v", "libx264"), "QuickTime MOV"),
        ("clip.m4v", (*_PICTURE, "-c:v", "libx264"), "M4V"),
        ("clip.3gp", (*_PICTURE, "-c:v", "libx264"), "3GP"),
        ("sound.m4a", ("-f", "lavfi", "-i", "sine=duration=1", "-c:a", "aac"), "M4A"),
        ("clip.mkv", (*_PICTURE, "-c:v", "libx264"), "Matroska / WebM"),
    ],
)
def test_the_container_is_named_as_the_file_declares_itself(
    make_video: MakeVideo, name: str, args: tuple[str, ...], named: str
) -> None:
    """FFmpeg 用同一个解复用器读 MOV、MP4、M4A、3GP，全名一律是"QuickTime / MOV"：这一族按文件
    自己声明的品牌写名字，其他格式照旧用 FFmpeg 的全名。"""
    assert probe(make_video(name, *args), fingerprint="x").container == named


@pytest.mark.parametrize(
    ("brand", "named"),
    [
        ("isom", "MP4"),
        ("iso6", "MP4"),
        ("mp42", "MP4"),
        ("avc1", "MP4"),
        ("qt  ", "QuickTime MOV"),
        ("M4A ", "M4A"),
        ("M4V ", "M4V"),
        ("3gp4", "3GP"),
        ("3g2a", "3G2"),
        # 认不出的品牌不猜，原样写出来
        ("heic", "QuickTime / MP4 一族（品牌 heic）"),
        # ISO 标准要求 MP4 一族声明品牌：不声明的只有老式 QuickTime 文件
        (None, "QuickTime MOV"),
        # 有品牌一栏却是空的、乱码（文件损坏）：不说成老式 QuickTime，乱码也不进地图
        ("", "QuickTime / MP4 一族（品牌读不出）"),
        ("    ", "QuickTime / MP4 一族（品牌读不出）"),
        ("\udcff\udcfe\udcfd\udcfc", "QuickTime / MP4 一族（品牌读不出）"),
    ],
)
def test_the_mov_family_is_named_by_its_brand(brand: str | None, named: str) -> None:
    assert mov_family(brand) == named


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
    assert info.picture().index == 1 and info.has_audio


@pytest.mark.parametrize("name", ["early.mp4", "early.mkv", "early.ts"])
def test_duration_runs_on_the_picture_clock(make_video: MakeVideo, name: str) -> None:
    """0:00 是画面的起点，片长也从画面的起点算：声音早开始 0.3 秒，结尾不多出 0.3 秒。"""
    path = make_video(
        name, "-itsoffset", "0.3", "-f", "lavfi", "-i", "testsrc2=size=160x120:rate=25:duration=2",
        "-f", "lavfi", "-i", "sine=duration=2.3",
        "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
    )  # fmt: skip
    assert 1_960 <= probe(path, fingerprint="x").duration_ms <= 2_060


def test_an_audio_file_runs_on_its_own_clock(make_video: MakeVideo) -> None:
    """纯音频文件也收：没有画面，0:00 是音轨的起点，片长按音轨算。"""
    path = make_video("audio.m4a", "-f", "lavfi", "-i", "sine=duration=1", "-c:a", "aac")
    info = probe(path, fingerprint="x")
    assert info.video is None and not info.has_picture
    assert info.has_audio and info.sound_index == 0
    assert 960 <= info.duration_ms <= 1_060


def test_cover_art_is_not_a_picture(make_video: MakeVideo) -> None:
    """MP3 带的封面在 FFmpeg 里是一条只有一张图的视频流（标着 attached_pic）：不算画面。"""
    cover = make_video("cover.png", "-f", "lavfi", "-i", "color=c=red:s=64x64", "-frames:v", "1")
    path = make_video(
        "song.mp3", "-f", "lavfi", "-i", "sine=duration=3", "-i", str(cover),
        "-map", "0:a", "-map", "1:v", "-c:a", "libmp3lame", "-c:v", "mjpeg",
        "-disposition:v:0", "attached_pic", "-id3v2_version", "3",
    )  # fmt: skip
    info = probe(path, fingerprint="x")
    assert info.video is None and info.has_audio
    assert info.duration_ms == 3_000
    # 记编码名（和 ffprobe 的 codec_name 一样），不记 FFmpeg 选来解它的解码器（mp3float）
    assert info.audio[0].codec == "mp3"


def test_a_file_with_neither_picture_nor_sound_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "lines.srt"
    path.write_text("1\n00:00:01,000 --> 00:00:02,000\n只有字幕\n", encoding="utf-8")
    with pytest.raises(UnsupportedInput, match="没有画面也没有音轨"):
        probe(path, fingerprint="x")


def test_file_ffmpeg_cannot_decode_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "notes.mp4"
    path.write_text("这不是视频")
    with pytest.raises(UnsupportedInput, match="不是 FFmpeg 能读的视频或音频文件"):
        probe(path, fingerprint="x")


def test_missing_file_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(UnsupportedInput, match="找不到"):
        probe(tmp_path / "nope.mp4", fingerprint="x")
