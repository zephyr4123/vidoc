"""声音图表的纯逻辑：分钟窗口、行距和刻度、逐行的分贝、最响的时刻、人声编号、逐秒表的排版。"""

import re

import pytest

from vidoc.watch.audio.core import (
    Heard,
    Levels,
    Sentence,
    SpanError,
    Window,
    check_within,
    label,
    loudest,
    minutes,
    number,
    parse_spans,
    rows,
    step,
    table,
    ticks,
    titles,
)

# 每 10 毫秒一格的均方功率：1.0 是 0 dBFS，0.01 是 -20 dBFS
LOUD, QUIET = 1.0, 0.01


def levels(full: list[float], start_ms: int = 0) -> Levels:
    return Levels(start_ms, full, [p / 2 for p in full], [p / 4 for p in full], [0.0] * len(full))


def test_minutes_cover_the_video_and_the_last_one_is_cut_at_the_end() -> None:
    assert minutes(89_000) == [Window(0, 60_000), Window(60_000, 89_000)]
    assert minutes(60_000) == [Window(0, 60_000)]
    assert minutes(60_001) == [Window(0, 60_000), Window(60_000, 60_001)]


@pytest.mark.parametrize(
    ("span_ms", "most", "expected"),
    [(60_000, 60, 1_000), (6_000, 60, 100), (1_000, 60, 20), (30_000, 60, 500),
     (600_000, 60, 10_000), (10, 60, 10), (60_000, 12, 5_000), (6_000, 12, 500),
     (60_000, 1_200, 50)],
)  # fmt: skip
def test_step_is_the_smallest_round_step_that_fits(span_ms: int, most: int, expected: int) -> None:
    """一分钟的表每行 1 秒、图每 5 秒一个标签；放大的一段按长短取，不超过 most 格。"""
    assert step(span_ms, most) == expected


def test_label_writes_whole_seconds_as_ids_and_the_rest_as_timestamps() -> None:
    assert label(5_000, 1_000) == "0:05"
    assert label(5_500, 500) == "0:05.50"
    assert label(5_000, 500) == "0:05.00"  # 同一张表里写法一致


def test_ticks_of_a_minute_are_every_second_with_a_label_every_five() -> None:
    t = ticks(Window(0, 60_000))
    assert t.minor == list(range(0, 60_001, 1_000))
    assert t.major == list(range(0, 60_001, 5_000))


def test_ticks_of_a_zoom_follow_its_length() -> None:
    t = ticks(Window(44_000, 50_000))
    assert t.minor[:3] == [44_000, 44_100, 44_200] and t.minor[-1] == 50_000
    assert t.major[:3] == [44_000, 44_500, 45_000]


def test_rows_average_power_and_keep_the_loudest_cell_as_peak() -> None:
    # 一秒 100 格：前 99 格很轻，最后一格很响（一记短促的重击）
    lv = levels([QUIET] * 99 + [LOUD] + [0.0] * 100)
    first, second = rows(lv, Window(0, 2_000), 1_000)
    assert first.start_ms == 0 and second.start_ms == 1_000
    assert first.peak_db == pytest.approx(0.0)
    assert first.mean_db == pytest.approx(-17.0, abs=0.1)  # 重击在均值里被摊薄
    assert first.low_db == pytest.approx(first.mean_db - 3.0, abs=0.1)
    assert first.high_db == -90.0
    assert (second.mean_db, second.peak_db) == (-90.0, -90.0)  # 数字静音记作 -90


def test_rows_start_from_the_window_not_from_the_levels() -> None:
    lv = levels([QUIET] * 100 + [LOUD] * 100, start_ms=43_000)  # 分析时前后多留了一段
    (row,) = rows(lv, Window(44_000, 45_000), 1_000)
    assert row.start_ms == 44_000 and row.mean_db == pytest.approx(0.0)


def test_loudest_is_the_earliest_loudest_cell() -> None:
    lv = levels([QUIET, LOUD, QUIET, LOUD])
    assert loudest(lv, Window(0, 40)) == (10, 0.0)
    assert loudest(lv, Window(20, 40)) == (30, 0.0)


def test_number_counts_sentences_through_the_whole_video() -> None:
    said = number([(3_200, 6_840, "第一句"), (7_100, 11_500, "第二句")])
    assert said == [Sentence(1, 3_200, 6_840, "第一句"), Sentence(2, 7_100, 11_500, "第二句")]


def _minute_table(heard: Heard | None) -> str:
    lv = levels([QUIET] * 100 + [LOUD] * 100 + [0.0] * 100)
    window = Window(0, 3_000)
    return table(
        "第 0 分钟的声音（0:00–0:02）", "m0000.png", window, rows(lv, window, 1_000),
        1_000, loudest(lv, window), heard,
    )  # fmt: skip


def test_table_has_one_row_a_second_and_a_bar_for_the_mean() -> None:
    text = _minute_table(None)
    assert text.startswith("# 第 0 分钟的声音（0:00–0:02）\n\n")
    assert "图：`m0000.png`。每行 1 秒。最响：0:01.00，0 dB。人声：未转写。" in text
    lines = text.split("```text\n")[1].split("```")[0].splitlines()
    assert lines[0].split() == ["时间", "均", "峰", "低", "中", "高"]
    assert lines[1].split() == ["0:00", "-20", "-20", "-23", "-26", "-90", "█" * 13]
    assert lines[2].split() == ["0:01", "0", "0", "-3", "-6", "-90", "█" * 20]
    assert lines[3].split() == ["0:02", "-90", "-90", "-90", "-90", "-90"]


def test_sentences_sit_under_the_row_where_they_start_in_this_table() -> None:
    said = [
        Sentence(1, 0, 400, "上一段说过来的"),  # 和窗口重叠，挂在第一行下面
        Sentence(2, 1_200, 2_600, "第二句"),
        Sentence(3, 5_000, 6_000, "不在这一段"),
    ]
    text = _minute_table(Heard("whisper.cpp ggml-small.bin", "zh", said))
    assert "人声 2 句（全片 3 句，whisper.cpp ggml-small.bin，语言 zh）。" in text
    body = text.split("```text\n")[1].split("```")[0].splitlines()
    assert body[2].strip() == "[1] 0:00–0:00 上一段说过来的"
    assert body[4].strip() == "[2] 0:01–0:02 第二句"
    assert "不在这一段" not in text


def test_transcribed_but_nothing_heard_is_said_plainly() -> None:
    assert "人声：没有识别出。" in _minute_table(Heard("whisper.cpp ggml-small.bin", None, []))


def test_spans_are_read_with_the_shared_time_notation() -> None:
    assert parse_spans(["0:44..0:50", "1:02.5..1:03"]) == [
        Window(44_000, 50_000),
        Window(62_500, 63_000),
    ]


@pytest.mark.parametrize(
    ("text", "says"),
    [("0:44", "一段时间写成 起..止"), ("0:50..0:44", "起点要早于终点"), ("0:4..0:50", "看不懂")],
)
def test_bad_spans_say_what_is_wrong(text: str, says: str) -> None:
    with pytest.raises(SpanError, match=says):
        parse_spans([text])


def test_spans_past_the_end_are_refused() -> None:
    check_within([Window(0, 89_000)], 89_000)
    with pytest.raises(SpanError, match=re.escape("超过视频时长 1:28.72")):
        check_within([Window(80_000, 90_000)], 88_720)


def test_titles_name_the_minute_or_the_span() -> None:
    assert titles(Window(60_000, 88_720), 1) == (
        "第 1 分钟的声音（1:00–1:28）",
        "minute 1  1:00-1:28",
    )
    assert titles(Window(44_000, 50_000), None) == ("0:44.00–0:50.00 的声音", "0:44.00-0:50.00")
