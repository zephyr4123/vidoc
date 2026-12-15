from vidoc.watch.index.core import ExtraSheet, MainSheet, Video, render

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
EXTRAS = [
    ExtraSheet("extra/m0000/s01.jpg", minute=0, second="0:01", breaks=3),
    ExtraSheet("extra/m0000/s04.jpg", minute=0, second="0:04", breaks=1),
]


def test_map_lists_every_main_sheet_with_its_seconds_and_extra_seconds() -> None:
    text = render(VIDEO, MAINS, EXTRAS, BASE)
    assert "| `main/m0000-p1.jpg` | 0:00–0:02 | 0:01 +3 |" in text
    assert "| `main/m0000-p2.jpg` | 0:03–0:04 | 0:04 +1 |" in text
    assert "| `main/m0001-p1.jpg` | 1:00–1:15 | — |" in text


def test_map_groups_by_minute_with_counts_and_where_extra_sheets_live() -> None:
    text = render(VIDEO, MAINS, EXTRAS, BASE)
    assert "## 第 0 分钟（0:00–0:04）" in text
    assert "主线图 2 张；补充图 2 张，在 `extra/m0000/`" in text
    assert "## 第 1 分钟（1:00–1:15）" in text
    assert "主线图 1 张；没有补充图" in text
    assert text.index("第 0 分钟") < text.index("第 1 分钟")


def test_map_header_states_the_video_and_sheet_counts() -> None:
    text = render(VIDEO, MAINS, EXTRAS, BASE)
    assert text.startswith("# demo.mp4\n")
    assert "1:15.40 · 1080×1920 竖屏 · 60 帧/秒 · 有音轨（尚未转写）" in text
    assert "主线图 3 张；补充图 2 张" in text
    assert "token" not in text
    assert "/videos/demo.mp4" in text


def test_orientation_and_silence_are_named_plainly() -> None:
    wide = Video("w.mp4", "/w.mp4", 5_000, 1920, 1080, 29.97, has_audio=False)
    text = render(wide, [MainSheet("main/m0000-p1.jpg", 0, ("0:00",))], [], BASE)
    assert "1920×1080 横屏 · 29.97 帧/秒 · 无音轨" in text


def test_map_warns_main_cells_may_stop_mid_change() -> None:
    """主线格取这一秒结束那一刻，可能停在转场或数字滚动中途：地图要提醒别把它当最终画面。"""
    text = render(VIDEO, MAINS, EXTRAS, BASE)
    assert "可能停在转场或数字滚动的中途" in text
    assert "以补充图或下一秒里停稳的画面为准" in text


def test_map_opens_with_its_own_absolute_dir() -> None:
    """产物在 ~/.vidoc/ 里，agent 的工作目录在别处：开头写明本目录，下面的相对路径才找得到。"""
    lines = render(VIDEO, MAINS, EXTRAS, BASE).splitlines()
    assert lines[0] == "# demo.mp4"
    assert lines[2] == f"本目录：`{BASE}/`，下面的路径都相对它。"


def test_detail_layer_names_the_command_and_its_four_forms() -> None:
    """细节这一层不让 agent 自己摸索 ffmpeg：直接写出取原画面的命令和写法。"""
    text = render(VIDEO, MAINS, EXTRAS, BASE)
    assert "vidoc frame /videos/demo.mp4" in text
    for form in ("`0:05`", "`0:05-1`", "`0:17.5`", "`0:14..0:16`"):
        assert form in text
    assert ".state/" not in text  # 程序自用的文件不再指给 agent
