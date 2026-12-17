from dataclasses import replace

from vidoc.watch.index import layers
from vidoc.watch.index.core import (
    ExtraSheet,
    MainSheet,
    Picture,
    Screen,
    Subtitle,
    Track,
    Video,
    facts,
    render,
)

H264 = Picture(
    codec="h264",
    profile="High",
    pixel_format="yuvj420p",
    bit_depth=8,
    color_range="full",
    primaries=None,
    transfer=None,
    bit_rate=4_339_621,
)
AAC = Track(
    codec="aac",
    profile="LC",
    rate=48_000,
    channels=2,
    layout="stereo",
    bit_rate=317_375,
    language=None,
)
VIDEO = Video(
    name="demo.mp4",
    path="/videos/demo.mp4",
    duration_ms=75_400,
    size_bytes=44_040_192,
    container="MP4",
    screen=Screen(1080, 1920, 60.0, H264),
    tracks=(AAC,),
    used=0,
    subtitles=(),
)
MAINS = [
    MainSheet("main/m0000-p1.jpg", seconds=("0:00", "0:01", "0:02")),
    MainSheet("main/m0000-p2.jpg", seconds=("0:03", "0:04")),
    MainSheet("main/m0001-p1.jpg", seconds=("1:00", "1:15")),
]
BASE = "/home/u/.vidoc/videos/demo-1a2b3c4d"
GUIDE = "/home/u/.vidoc/skill/SKILL.md"
EXTRAS = [
    ExtraSheet(second="0:01", breaks=3),
    ExtraSheet(second="0:04", breaks=1),
]


def _browsed(mains: int, extras: int) -> layers.Have:
    """只跑过逐秒浏览的视频目录。"""
    browsed = layers.Browsed(mains=mains, extras=extras, budget=3000, size=2_400_000)
    return layers.Have(
        browsed=browsed, picture_changes=True, charts=None, track=None, transcripts=(),
        overlaid=None, details=0, detail_size=0,
    )  # fmt: skip


HAVE = _browsed(len(MAINS), len(EXTRAS))


def test_map_lists_every_main_sheet_with_its_seconds_and_extra_seconds() -> None:
    text = render(VIDEO, HAVE, MAINS, EXTRAS, BASE, GUIDE)
    assert "| `main/m0000-p1.jpg` | 0:00–0:02 | 0:01 +3 |" in text
    assert "| `main/m0000-p2.jpg` | 0:03–0:04 | 0:04 +1 |" in text
    assert "| `main/m0001-p1.jpg` | 1:00–1:15 | — |" in text


def test_seconds_with_extra_sheets_in_a_row_are_written_as_one_run() -> None:
    """连着几秒都有补充图写成一段，+N 是这几秒一共变了几次（第三轮：52 分钟的课逐秒列出
    792 秒，地图 1.8 万字，近一半是这一列）。不连着的照旧一秒一项。"""
    mains = [MainSheet("main/m0000-p1.jpg", seconds=tuple(f"0:0{i}" for i in range(8)))]
    extras = [
        ExtraSheet(second=f"0:0{i}", breaks=n) for i, n in [(1, 3), (2, 2), (3, 4), (5, 1), (7, 2)]
    ]
    text = render(VIDEO, HAVE, mains, extras, BASE, GUIDE)
    assert "| `main/m0000-p1.jpg` | 0:00–0:07 | 0:01–0:03 +9 · 0:05 +1 · 0:07 +2 |" in text


def test_runs_follow_the_seconds_not_their_order_on_the_sheet() -> None:
    """挨着排的两格不一定是挨着的两秒：按秒的编号判断连没连着。"""
    mains = [MainSheet("main/m0001-p1.jpg", seconds=("1:00", "1:15", "1:16"))]
    extras = [ExtraSheet(second=s, breaks=1) for s in ("1:00", "1:15", "1:16")]
    text = render(VIDEO, HAVE, mains, extras, BASE, GUIDE)
    assert "| 1:00 +1 · 1:15–1:16 +2 |" in text


def test_map_is_one_table_for_the_whole_video() -> None:
    """不按分钟分节：每分钟一节的标题、小结和表头，在 52 分钟的课上占了地图一半。分钟看主线图的
    文件名（m0001），补充图的路径规则在 skill 里。"""
    text = render(VIDEO, HAVE, MAINS, EXTRAS, BASE, GUIDE)
    sections = [line for line in text.splitlines() if line.startswith("## ")]
    assert sections == ["## 已有", "## 还没有", "## 逐秒"]
    assert text.count("| 主线图 | 覆盖 | 有补充图的秒 |") == 1
    rows = [line for line in text.splitlines() if line.startswith("| `main/")]
    assert [r.split("`")[1] for r in rows] == [m.file for m in MAINS]


def test_map_header_states_the_video_and_sheet_counts() -> None:
    text = render(VIDEO, HAVE, MAINS, EXTRAS, BASE, GUIDE)
    assert text.startswith("# demo.mp4\n")
    assert "1:15.40 · 1080×1920 竖屏 · 60 帧/秒" in text
    # 声音按需生成：还没有的写明哪条命令出、要多久
    assert "audio/" not in text
    assert "- 声音图表 vidoc audio（不到 10 秒）：" in text
    assert "主线图 3 张；补充图 2 张" in text
    assert "token" not in text
    assert "/videos/demo.mp4" in text


def test_orientation_and_silence_are_named_plainly() -> None:
    wide = replace(VIDEO, screen=Screen(1920, 1080, 29.97, H264), tracks=(), used=None)
    text = render(wide, HAVE, [MainSheet("main/m0000-p1.jpg", ("0:00",))], [], BASE, GUIDE)
    assert "1920×1080 横屏 · 29.97 帧/秒" in text
    assert "音轨：无" in text.splitlines()


def test_technical_facts_follow_the_overview() -> None:
    """容器、编码、像素格式、码率、音轨：审片要看的事实，每样写一行，读不出的不写。
    大小和码率同一个十进制口径：用这一行的数验算对得上（44.0×8/75.4 = 4.67）。"""
    lines = render(VIDEO, HAVE, MAINS, EXTRAS, BASE, GUIDE).splitlines()
    assert "文件：MP4 · 44.0 MB · 平均 4.67 Mbps" in lines
    assert "画面：h264 High · yuvj420p（8 位，全范围） · 4.34 Mbps" in lines
    assert "音轨：aac LC · 48 kHz 立体声 · 317 kbps" in lines
    assert not any(line.startswith("内嵌字幕") for line in lines)


def test_a_rate_that_rounds_to_1000_kbps_is_written_in_mbps() -> None:
    """取三位有效数字后到了 1000 kbps，就写成 1 Mbps，不写成科学计数法。"""
    for rate, shown in [(999_499, "999 kbps"), (999_600, "1 Mbps")]:
        text = render(
            replace(VIDEO, screen=Screen(1080, 1920, 60.0, replace(H264, bit_rate=rate))),
            HAVE,
            MAINS,
            EXTRAS,
            BASE,
            GUIDE,
        )
        assert f"（8 位，全范围） · {shown}" in text


def test_hdr_is_named_by_its_transfer() -> None:
    hlg = Picture("hevc", "Main 10", "yuv420p10le", 10, "limited", "BT2020", "ARIB_STD_B67", None)
    text = render(
        replace(VIDEO, screen=Screen(1080, 1920, 60.0, hlg)), HAVE, MAINS, EXTRAS, BASE, GUIDE
    )
    assert "画面：hevc Main 10 · yuv420p10le（10 位，有限范围） · 色域 BT2020 · HDR（HLG）" in text
    pq = replace(hlg, transfer="SMPTE2084", color_range=None)
    assert "yuv420p10le（10 位） · 色域 BT2020 · HDR（PQ）" in render(
        replace(VIDEO, screen=Screen(1080, 1920, 60.0, pq)), HAVE, MAINS, EXTRAS, BASE, GUIDE
    )


def test_every_track_is_listed_and_the_one_vidoc_uses_is_named() -> None:
    """iPhone 的 MOV 另带一条 FFmpeg 解不了的空间音频：都列出来，说明声音图来自哪一条。"""
    unknown = Track(
        codec=None,
        profile=None,
        rate=None,
        channels=None,
        layout=None,
        bit_rate=None,
        language=None,
    )
    dub = replace(
        AAC, codec="ac3", profile=None, rate=44_100, channels=6, layout="5.1(side)",
        bit_rate=384_000, language="jpn",
    )  # fmt: skip
    video = replace(VIDEO, tracks=(AAC, unknown, dub), used=0)
    lines = render(video, HAVE, MAINS, EXTRAS, BASE, GUIDE).splitlines()
    assert (
        "音轨 3 条：vidoc 用第 1 条，aac LC · 48 kHz 立体声 · 317 kbps；"
        "第 2 条，FFmpeg 解不了的编码；第 3 条，ac3 · 44.1 kHz 6 声道（5.1(side)） · 384 kbps · jpn"
    ) in lines


def test_embedded_subtitles_are_listed() -> None:
    subtitles = (Subtitle("mov_text", "eng"), Subtitle("subrip", None), Subtitle(None, "jpn"))
    text = render(replace(VIDEO, subtitles=subtitles), HAVE, MAINS, EXTRAS, BASE, GUIDE)
    # 解不了的编码和音轨用同一个说法
    assert "内嵌字幕 3 条：mov_text · eng；subrip；FFmpeg 解不了的编码 · jpn" in text


def test_map_opens_with_its_own_absolute_dir() -> None:
    """产物在 ~/.vidoc/ 里，agent 的工作目录在别处：开头写明本目录，下面的相对路径才找得到。"""
    lines = render(VIDEO, HAVE, MAINS, EXTRAS, BASE, GUIDE).splitlines()
    assert lines[0] == "# demo.mp4"
    assert lines[2] == f"本目录：`{BASE}/`，下面的路径都相对它。"


def test_map_points_to_the_guide_right_after_its_own_dir() -> None:
    lines = render(VIDEO, HAVE, MAINS, EXTRAS, BASE, GUIDE).splitlines()
    assert lines[3] == GUIDE_LINE
    assert "原视频：`/videos/demo.mp4`" in lines


GUIDE_LINE = (
    f"这是 vidoc 给这个视频生成的目录，每条 vidoc 命令结束时按这里实际有的重写；读法见 `{GUIDE}`。"
)
VP9 = replace(
    H264, codec="vp9", profile=None, pixel_format="yuv420p", color_range=None, bit_rate=None
)


def test_map_holds_only_facts_of_its_own_video() -> None:
    """换个视频还原样成立的话归 skill：两个视频的地图，除了指路和表头，没有一句相同。"""
    other = render(
        Video(
            name="talk.mkv",
            path="/elsewhere/talk.mkv",
            duration_ms=9_000,
            size_bytes=1_048_576,
            container="Matroska / WebM",
            screen=Screen(1280, 720, 25.0, VP9),
            tracks=(),
            used=None,
            subtitles=(),
        ),
        _browsed(1, 1),
        [MainSheet("main/m0000-p1.jpg", seconds=("0:00", "0:08"))],
        [ExtraSheet(second="0:07", breaks=2)],
        "/home/u/.vidoc/videos/talk-9f8e7d6c",
        GUIDE,
    )
    scaffold = {
        "", "## 已有", "- 基本信息：上面几行", "## 逐秒",
        "| 主线图 | 覆盖 | 有补充图的秒 |", "|---|---|---|",
    }  # fmt: skip
    shared = set(render(VIDEO, HAVE, MAINS, EXTRAS, BASE, GUIDE).splitlines()) & set(
        other.splitlines()
    )
    assert shared - scaffold == {GUIDE_LINE}


def test_an_audio_file_has_the_same_facts_without_a_picture() -> None:
    """音频文件没有画面：时长后面写明，其余（文件、音轨）照样写。"""
    lines = facts(replace(VIDEO, name="song.mp3", container="MP3", screen=None))
    assert lines[0] == "1:15.40 · 没有画面（音频文件）"
    assert lines[1].startswith("文件：MP3 · 44.0 MB")
    assert not any(line.startswith("画面：") for line in lines)
    assert "音轨：aac LC · 48 kHz 立体声 · 317 kbps" in lines
