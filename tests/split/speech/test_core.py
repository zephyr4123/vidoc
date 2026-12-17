from vidoc.split.speech.core import Line, tidy


def test_tidy_strips_text_and_drops_empty_lines() -> None:
    lines = [Line(0, 900, "  你好 "), Line(900, 1500, "   "), Line(1500, 2000, "")]
    assert tidy(lines, 0, 10_000) == [Line(0, 900, "你好")]


def test_tidy_keeps_lines_inside_the_video() -> None:
    """引擎给的时间可能超出音轨：裁进 [0, 片长]，整句在片尾之后的丢掉。"""
    lines = [Line(-120, 800, "开头"), Line(9_500, 10_400, "结尾"), Line(10_000, 10_600, "片外")]
    assert tidy(lines, 0, 10_000) == [Line(0, 800, "开头"), Line(9_500, 10_000, "结尾")]


def test_tidy_orders_by_start_and_never_ends_before_it_starts() -> None:
    lines = [Line(3_000, 2_900, "倒着的"), Line(1_000, 2_000, "先说的")]
    assert tidy(lines, 0, 10_000) == [
        Line(1_000, 2_000, "先说的"),
        Line(3_000, 3_000, "倒着的"),
    ]


def test_tidy_puts_a_piece_heard_on_its_own_back_on_the_film_clock() -> None:
    """单独听的一段：引擎给的时间从这一段的开头算，加回全片的时间，裁到段尾。"""
    lines = [Line(-50, 400, "开口"), Line(800, 1_500, "跨过段尾")]
    assert tidy(lines, 60_000, 61_000) == [
        Line(60_000, 60_400, "开口"),
        Line(60_800, 61_000, "跨过段尾"),
    ]


def test_tidy_keeps_whatever_the_engine_calls_a_sentence() -> None:
    """哪些输出不算人声是各引擎自己的习惯（如 whisper 的 [BLANK_AUDIO]），在引擎里去掉。"""
    assert tidy([Line(0, 1_000, "(laughs) 你好")], 0, 10_000) == [Line(0, 1_000, "(laughs) 你好")]
