import pytest

from vidoc.timeline.ids import break_id, parse_second, parse_span, parse_time, second_id, timestamp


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
    [(0, "0:00.00"), (5200, "0:05.20"), (60083, "1:00.08"), (3725999, "1:02:05.99")],
)
def test_timestamp_uses_the_same_clock_as_ids(ms: int, expected: str) -> None:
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
     ("0:05.1234", None), ("0:05.-1", None), ("x", None)],
)  # fmt: skip
def test_parse_time_reads_timestamps_back(text: str, expected: int | None) -> None:
    assert parse_time(text) == expected


@pytest.mark.parametrize("ms", [0, 5, 990, 5530, 60080, 3_725_120])
def test_parse_time_inverts_timestamp(ms: int) -> None:
    """产物里打印的时间原样写回命令，取到的是同一刻（精确到 10 毫秒，timestamp 只写到这一位）。"""
    assert parse_time(timestamp(ms)) == ms // 10 * 10


@pytest.mark.parametrize(
    ("text", "expected"),
    [("0:44..0:50", (44_000, 50_000)), ("0:44.5..0:46", (44_500, 46_000)),
     ("0:50..0:44", (50_000, 44_000)),
     ("0:44", None), ("0:44..", None), ("..0:50", None), ("0:44..x", None)],
)  # fmt: skip
def test_parse_span_reads_both_ends(text: str, expected: tuple[int, int] | None) -> None:
    """一段时间两端都按时间写；先后对不对由调用方判断，好报出各自的说法。"""
    assert parse_span(text) == expected
