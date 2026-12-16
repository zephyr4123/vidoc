from dataclasses import replace

from vidoc.watch.index.core import ExtraSheet, MainSheet, Picture, Subtitle, Track, Video, render

H264 = Picture("h264", "High", "yuvj420p", 8, "full", None, None, 4_339_621)
AAC = Track("aac", "LC", 48_000, 2, "stereo", 317_375, None)
VIDEO = Video(
    name="demo.mp4",
    path="/videos/demo.mp4",
    duration_ms=75_400,
    width=1080,
    height=1920,
    fps=60.0,
    size_bytes=44_040_192,
    container="QuickTime / MOV",
    picture=H264,
    tracks=(AAC,),
    used=0,
    subtitles=(),
)
MAINS = [
    MainSheet("main/m0000-p1.jpg", minute=0, seconds=("0:00", "0:01", "0:02")),
    MainSheet("main/m0000-p2.jpg", minute=0, seconds=("0:03", "0:04")),
    MainSheet("main/m0001-p1.jpg", minute=1, seconds=("1:00", "1:15")),
]
BASE = "/home/u/.vidoc/videos/demo-1a2b3c4d"
GUIDE = "/home/u/.vidoc/skill/SKILL.md"
EXTRAS = [
    ExtraSheet("extra/m0000/s01.jpg", minute=0, second="0:01", breaks=3),
    ExtraSheet("extra/m0000/s04.jpg", minute=0, second="0:04", breaks=1),
]


def test_map_lists_every_main_sheet_with_its_seconds_and_extra_seconds() -> None:
    text = render(VIDEO, MAINS, EXTRAS, BASE, GUIDE)
    assert "| `main/m0000-p1.jpg` | 0:00–0:02 | 0:01 +3 |" in text
    assert "| `main/m0000-p2.jpg` | 0:03–0:04 | 0:04 +1 |" in text
    assert "| `main/m0001-p1.jpg` | 1:00–1:15 | — |" in text


def test_map_groups_by_minute_with_counts_and_where_extra_sheets_live() -> None:
    text = render(VIDEO, MAINS, EXTRAS, BASE, GUIDE)
    assert "## 第 0 分钟（0:00–0:04）" in text
    assert "主线图 2 张；补充图 2 张，在 `extra/m0000/`" in text
    assert "## 第 1 分钟（1:00–1:15）" in text
    assert "主线图 1 张；没有补充图" in text
    assert text.index("第 0 分钟") < text.index("第 1 分钟")


def test_map_header_states_the_video_and_sheet_counts() -> None:
    text = render(VIDEO, MAINS, EXTRAS, BASE, GUIDE)
    assert text.startswith("# demo.mp4\n")
    assert "1:15.40 · 1080×1920 竖屏 · 60 帧/秒" in text
    assert "转写" not in text and "audio/" not in text  # 声音按需生成，不进地图
    assert "主线图 3 张；补充图 2 张" in text
    assert "token" not in text
    assert "/videos/demo.mp4" in text


def test_orientation_and_silence_are_named_plainly() -> None:
    wide = replace(VIDEO, width=1920, height=1080, fps=29.97, tracks=(), used=None)
    text = render(wide, [MainSheet("main/m0000-p1.jpg", 0, ("0:00",))], [], BASE, GUIDE)
    assert "1920×1080 横屏 · 29.97 帧/秒" in text
    assert "音轨：无" in text.splitlines()


def test_technical_facts_follow_the_overview() -> None:
    """容器、编码、像素格式、码率、音轨：审片要看的事实，每样写一行，读不出的不写。"""
    lines = render(VIDEO, MAINS, EXTRAS, BASE, GUIDE).splitlines()
    assert "文件：QuickTime / MOV · 42.0 MB · 平均 4.67 Mbps" in lines
    assert "画面：h264 High · yuvj420p（8 位，全范围） · 4.34 Mbps" in lines
    assert "音轨：aac LC · 48 kHz 立体声 · 317 kbps" in lines
    assert not any(line.startswith("内嵌字幕") for line in lines)


def test_hdr_is_named_by_its_transfer() -> None:
    hlg = Picture("hevc", "Main 10", "yuv420p10le", 10, "limited", "BT2020", "ARIB_STD_B67", None)
    text = render(replace(VIDEO, picture=hlg), MAINS, EXTRAS, BASE, GUIDE)
    assert "画面：hevc Main 10 · yuv420p10le（10 位，有限范围） · 色域 BT2020 · HDR（HLG）" in text
    pq = replace(hlg, transfer="SMPTE2084", color_range=None)
    assert "yuv420p10le（10 位） · 色域 BT2020 · HDR（PQ）" in render(
        replace(VIDEO, picture=pq), MAINS, EXTRAS, BASE, GUIDE
    )


def test_every_track_is_listed_and_the_one_vidoc_uses_is_named() -> None:
    """iPhone 的 MOV 另带一条 FFmpeg 解不了的空间音频：都列出来，说明声音图来自哪一条。"""
    unknown = Track(None, None, None, None, None, None, None)
    dub = Track("ac3", None, 44_100, 6, "5.1(side)", 384_000, "jpn")
    video = replace(VIDEO, tracks=(AAC, unknown, dub), used=0)
    lines = render(video, MAINS, EXTRAS, BASE, GUIDE).splitlines()
    assert (
        "音轨 3 条：vidoc 用第 1 条，aac LC · 48 kHz 立体声 · 317 kbps；"
        "第 2 条，FFmpeg 解不了的编码；第 3 条，ac3 · 44.1 kHz 6 声道（5.1(side)） · 384 kbps · jpn"
    ) in lines


def test_embedded_subtitles_are_listed() -> None:
    video = replace(VIDEO, subtitles=(Subtitle("mov_text", "eng"), Subtitle("srt", None)))
    assert "内嵌字幕 2 条：mov_text · eng；srt" in render(video, MAINS, EXTRAS, BASE, GUIDE)


def test_map_opens_with_its_own_absolute_dir() -> None:
    """产物在 ~/.vidoc/ 里，agent 的工作目录在别处：开头写明本目录，下面的相对路径才找得到。"""
    lines = render(VIDEO, MAINS, EXTRAS, BASE, GUIDE).splitlines()
    assert lines[0] == "# demo.mp4"
    assert lines[2] == f"本目录：`{BASE}/`，下面的路径都相对它。"


def test_map_points_to_the_guide_right_after_its_own_dir() -> None:
    lines = render(VIDEO, MAINS, EXTRAS, BASE, GUIDE).splitlines()
    assert lines[3] == f"这是 vidoc 生成的视频地图，读法见 `{GUIDE}`。"
    assert "原视频：`/videos/demo.mp4`" in lines


def test_map_holds_only_facts_of_its_own_video() -> None:
    """换个视频还原样成立的话归 skill：两个视频的地图，除了指路和表头，没有一句相同。"""
    other = render(
        Video(
            "talk.mkv",
            "/elsewhere/talk.mkv",
            9_000,
            1280,
            720,
            25.0,
            1_048_576,
            "Matroska / WebM",
            Picture("vp9", None, "yuv420p", 8, None, None, None, None),
            (),
            None,
            (),
        ),
        [MainSheet("main/m0000-p1.jpg", minute=0, seconds=("0:00", "0:08"))],
        [ExtraSheet("extra/m0000/s07.jpg", minute=0, second="0:07", breaks=2)],
        "/home/u/.vidoc/videos/talk-9f8e7d6c",
        GUIDE,
    )
    scaffold = {"", "| 主线图 | 覆盖 | 有补充图的秒 |", "|---|---|---|"}
    shared = set(render(VIDEO, MAINS, EXTRAS, BASE, GUIDE).splitlines()) & set(other.splitlines())
    assert shared - scaffold == {f"这是 vidoc 生成的视频地图，读法见 `{GUIDE}`。"}
