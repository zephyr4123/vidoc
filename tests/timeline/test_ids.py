import re

import pytest

from vidoc.timeline.ids import (
    Span,
    SpanError,
    break_id,
    check_within,
    parse_second,
    parse_span,
    parse_time,
    second_id,
    span_text,
    timestamp,
)


@pytest.mark.parametrize(
    ("second", "expected"),
    [(0, "0:00"), (5, "0:05"), (65, "1:05"), (3599, "59:59"), (3600, "1:00:00"), (3725, "1:02:05")],
)
def test_second_id_reads_as_clock_time(second: int, expected: str) -> None:
    assert second_id(second) == expected


def test_break_id_carries_its_second() -> None:
    assert break_id(5, 1) == "0:05-1"
    assert break_id(3725, 12) == "1:02:05-12"


@pytest.mark.parametrize(("second", "n"), [(-1, 1), (0, 0)])
def test_invalid_numbers_are_rejected(second: int, n: int) -> None:
    with pytest.raises(ValueError):
        break_id(second, n)


@pytest.mark.parametrize(
    ("ms", "expected"),
    [(0, "0:00.00"), (5200, "0:05.20"), (60080, "1:00.08"), (133, "0:00.133"),
     (60083, "1:00.083"), (3725999, "1:02:05.999")],
)  # fmt: skip
def test_timestamp_uses_the_same_clock_as_ids(ms: int, expected: str) -> None:
    """落在 10 毫秒上写两位小数，否则写到毫秒：写的就是那一刻，不截掉。"""
    assert timestamp(ms) == expected


def test_timestamp_rejects_negative_time() -> None:
    with pytest.raises(ValueError):
        timestamp(-1)


@pytest.mark.parametrize(
    ("text", "expected"),
    [("0:05", 5), ("1:02", 62), ("1:02:05", 3725),
     ("0:5", None), ("0:60", None), ("5", None), ("a:05", None)],
)  # fmt: skip
def test_parse_second_reads_the_id_back(text: str, expected: int | None) -> None:
    assert parse_second(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [("0:05", 5000), ("0:05.5", 5500), ("0:05.53", 5530), ("1:00.08", 60080), ("0:05.", None),
     ("0:05.1234", None), ("0:05.-1", None), ("x", None),
     # 几千位的数 Python 转不了：和别的写法错一样读不出，不抛别的错
     ("9" * 5000 + ":00", None)],
)  # fmt: skip
def test_parse_time_reads_timestamps_back(text: str, expected: int | None) -> None:
    assert parse_time(text) == expected


def test_parse_time_inverts_timestamp() -> None:
    """产物里打印的时间原样写回命令，取到的是同一刻，精确到毫秒（帧时间常常不落在 10 毫秒上）。"""
    for ms in [*range(0, 3_000), *range(3_599_000, 3_601_000), 3_725_123]:
        assert parse_time(timestamp(ms)) == ms


@pytest.mark.parametrize(
    ("text", "expected"),
    [("0:44..0:50", Span(44_000, 50_000)), ("0:44.5..0:46", Span(44_500, 46_000)),
     ("0:00.133..0:00.2", Span(133, 200))],
)  # fmt: skip
def test_parse_span_reads_both_ends(text: str, expected: Span) -> None:
    assert parse_span(text) == expected


@pytest.mark.parametrize(
    ("text", "says"),
    [("0:44", "看不懂"), ("0:44..", "看不懂"), ("..0:50", "看不懂"), ("0:44..x", "看不懂"),
     ("0:50..0:44", "起点要早于终点"), ("0:44..0:44", "起点要早于终点"),
     ("9" * 5000 + ":00..1:00", "看不懂")],
)  # fmt: skip
def test_parse_span_says_what_is_wrong(text: str, says: str) -> None:
    with pytest.raises(SpanError, match=says):
        parse_span(text)


def test_span_text_is_read_back_as_the_same_span() -> None:
    """产物里打印的一段时间（半开区间）原样写回命令，是同一段。"""
    for span in [Span(0, 1_000), Span(44_000, 50_000), Span(133, 967), Span(3_599_990, 3_600_010)]:
        assert parse_span(span_text(span)) == span


def test_check_within_rejects_a_span_past_the_end() -> None:
    check_within(Span(0, 3_000), 3_000)
    with pytest.raises(SpanError, match=re.escape("0:02.00..0:03.01：超过视频时长 0:03.00")):
        check_within(Span(2_000, 3_010), 3_000)
