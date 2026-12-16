from vidoc.split.speech.core import Line, tidy


def test_tidy_strips_text_and_drops_empty_lines() -> None:
    lines = [Line(0, 900, "  你好 "), Line(900, 1500, "   "), Line(1500, 2000, "")]
    assert tidy(lines, duration_ms=10_000) == [Line(0, 900, "你好")]


def test_tidy_keeps_lines_inside_the_video() -> None:
    """模型给的时间可能超出音轨：裁进 [0, 片长]，整句在片尾之后的丢掉。"""
    lines = [Line(-120, 800, "开头"), Line(9_500, 10_400, "结尾"), Line(10_000, 10_600, "片外")]
    assert tidy(lines, duration_ms=10_000) == [Line(0, 800, "开头"), Line(9_500, 10_000, "结尾")]


def test_tidy_orders_by_start_and_never_ends_before_it_starts() -> None:
    lines = [Line(3_000, 2_900, "倒着的"), Line(1_000, 2_000, "先说的")]
    assert tidy(lines, duration_ms=10_000) == [
        Line(1_000, 2_000, "先说的"),
        Line(3_000, 3_000, "倒着的"),
    ]


def test_tidy_drops_lines_that_only_name_a_sound() -> None:
    """whisper 把没人说话的段落标成 [BLANK_AUDIO]、(upbeat music)、♪：不是人声，不算句子。"""
    lines = [
        Line(0, 1_000, "[BLANK_AUDIO]"), Line(1_000, 2_000, " (upbeat music) "),
        Line(2_000, 3_000, "♪ ♪"), Line(3_000, 4_000, "（音乐）"), Line(4_000, 5_000, "【掌声】"),
        Line(5_000, 6_000, "(laughs) 你好"),
    ]  # fmt: skip
    assert tidy(lines, duration_ms=10_000) == [Line(5_000, 6_000, "(laughs) 你好")]
