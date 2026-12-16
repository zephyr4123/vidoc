from vidoc.split.speech.core import Line, tidy


def test_tidy_strips_text_and_drops_empty_lines() -> None:
    lines = [Line(0, 900, "  你好 "), Line(900, 1500, "   "), Line(1500, 2000, "")]
    assert tidy(lines, duration_ms=10_000) == [Line(0, 900, "你好")]


def test_tidy_keeps_lines_inside_the_video() -> None:
    """时间按声音流和画面流的起点差校正过，可能落到片头之前或片尾之后：裁进片长，整句在片尾之后的丢掉。"""
    lines = [Line(-120, 800, "开头"), Line(9_500, 10_400, "结尾"), Line(10_000, 10_600, "片外")]
    assert tidy(lines, duration_ms=10_000) == [Line(0, 800, "开头"), Line(9_500, 10_000, "结尾")]


def test_tidy_orders_by_start_and_never_ends_before_it_starts() -> None:
    lines = [Line(3_000, 2_900, "倒着的"), Line(1_000, 2_000, "先说的")]
    assert tidy(lines, duration_ms=10_000) == [
        Line(1_000, 2_000, "先说的"),
        Line(3_000, 3_000, "倒着的"),
    ]
