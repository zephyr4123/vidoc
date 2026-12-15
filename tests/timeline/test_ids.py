import pytest

from vidoc.timeline.ids import break_id, second_id, timestamp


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
