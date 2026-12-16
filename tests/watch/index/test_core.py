from vidoc.watch.index.core import (
    ExtraSheet,
    MainSheet,
    Sentence,
    Speech,
    Video,
    render,
    speech_pages,
)

VIDEO = Video(
    name="demo.mp4",
    path="/videos/demo.mp4",
    duration_ms=75_400,
    width=1080,
    height=1920,
    fps=60.0,
    has_audio=True,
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
SPEECH = Speech(
    "zh",
    (
        Sentence(3_200, 6_840, "咖啡豆其实是一种水果的种子。"),
        Sentence(59_500, 61_200, "跨过一分钟的话"),
        Sentence(62_000, 63_000, "第二分钟"),
    ),
)
NO_SPEECH = Speech(None, ())


def test_map_lists_every_main_sheet_with_its_seconds_and_extra_seconds() -> None:
    text = render(VIDEO, MAINS, EXTRAS, SPEECH, BASE, GUIDE)
    assert "| `main/m0000-p1.jpg` | 0:00–0:02 | 0:01 +3 |" in text
    assert "| `main/m0000-p2.jpg` | 0:03–0:04 | 0:04 +1 |" in text
    assert "| `main/m0001-p1.jpg` | 1:00–1:15 | — |" in text


def test_map_groups_by_minute_with_counts_and_where_extra_sheets_live() -> None:
    text = render(VIDEO, MAINS, EXTRAS, SPEECH, BASE, GUIDE)
    assert "## 第 0 分钟（0:00–0:04）" in text
    assert "主线图 2 张；补充图 2 张，在 `extra/m0000/`；人声 2 句，在 `speech/m0000.md`" in text
    assert "## 第 1 分钟（1:00–1:15）" in text
    assert "主线图 1 张；没有补充图；人声 1 句，在 `speech/m0001.md`" in text
    assert text.index("第 0 分钟") < text.index("第 1 分钟")


def test_map_header_states_the_video_and_sheet_counts() -> None:
    text = render(VIDEO, MAINS, EXTRAS, SPEECH, BASE, GUIDE)
    assert text.startswith("# demo.mp4\n")
    assert "1:15.40 · 1080×1920 竖屏 · 60 帧/秒 · 有音轨，人声已转写（语言 zh）" in text
    assert "主线图 3 张；补充图 2 张；人声 3 句" in text
    assert "token" not in text
    assert "/videos/demo.mp4" in text


def test_orientation_and_silence_are_named_plainly() -> None:
    wide = Video("w.mp4", "/w.mp4", 5_000, 1920, 1080, 29.97, has_audio=False)
    text = render(wide, [MainSheet("main/m0000-p1.jpg", 0, ("0:00",))], [], NO_SPEECH, BASE, GUIDE)
    assert "1920×1080 横屏 · 29.97 帧/秒 · 无音轨" in text


def test_map_opens_with_its_own_absolute_dir() -> None:
    """产物在 ~/.vidoc/ 里，agent 的工作目录在别处：开头写明本目录，下面的相对路径才找得到。"""
    lines = render(VIDEO, MAINS, EXTRAS, SPEECH, BASE, GUIDE).splitlines()
    assert lines[0] == "# demo.mp4"
    assert lines[2] == f"本目录：`{BASE}/`，下面的路径都相对它。"


def test_map_points_to_the_guide_right_after_its_own_dir() -> None:
    lines = render(VIDEO, MAINS, EXTRAS, SPEECH, BASE, GUIDE).splitlines()
    assert lines[3] == f"这是 vidoc 生成的视频地图，读法见 `{GUIDE}`。"
    assert "原视频：`/videos/demo.mp4`" in lines


def test_map_holds_only_facts_of_its_own_video() -> None:
    """换个视频还原样成立的话归 skill：两个视频的地图，除了指路和表头，没有一句相同。"""
    other = render(
        Video("talk.mkv", "/elsewhere/talk.mkv", 9_000, 1280, 720, 25.0, has_audio=False),
        [MainSheet("main/m0000-p1.jpg", minute=0, seconds=("0:00", "0:08"))],
        [ExtraSheet("extra/m0000/s07.jpg", minute=0, second="0:07", breaks=2)],
        NO_SPEECH,
        "/home/u/.vidoc/videos/talk-9f8e7d6c",
        GUIDE,
    )
    scaffold = {"", "| 主线图 | 覆盖 | 有补充图的秒 |", "|---|---|---|"}
    shared = set(render(VIDEO, MAINS, EXTRAS, SPEECH, BASE, GUIDE).splitlines()) & set(
        other.splitlines()
    )
    assert shared - scaffold == {f"这是 vidoc 生成的视频地图，读法见 `{GUIDE}`。"}


def test_minute_without_speech_says_so_when_the_video_has_speech() -> None:
    early = Speech("zh", (Sentence(3_200, 6_840, "只在第 0 分钟说话"),))
    text = render(VIDEO, MAINS, EXTRAS, early, BASE, GUIDE)
    assert "主线图 1 张；没有补充图；这一分钟没有人声" in text
    assert "speech/m0001.md" not in text


def test_audio_without_speech_is_named_and_points_nowhere() -> None:
    text = render(VIDEO, MAINS, EXTRAS, NO_SPEECH, BASE, GUIDE)
    assert "60 帧/秒 · 有音轨，没有识别出人声" in text
    assert "人声" not in text.replace("有音轨，没有识别出人声", "")
    assert "speech/" not in text


def test_speech_pages_go_one_per_minute_by_where_each_sentence_starts() -> None:
    """跨分钟的句子归它开始的那一分钟；时间和格子编号同一种写法，开头的秒就是主线格。"""
    assert speech_pages(SPEECH) == [
        (
            "speech/m0000.md",
            "# 第 0 分钟的人声\n\n"
            "- 0:03.20–0:06.84 咖啡豆其实是一种水果的种子。\n"
            "- 0:59.50–1:01.20 跨过一分钟的话\n",
        ),
        ("speech/m0001.md", "# 第 1 分钟的人声\n\n- 1:02.00–1:03.00 第二分钟\n"),
    ]


def test_no_speech_no_pages() -> None:
    assert speech_pages(NO_SPEECH) == []
