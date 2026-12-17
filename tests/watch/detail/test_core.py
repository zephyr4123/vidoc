from itertools import pairwise

import pytest

from vidoc.timeline.ids import Span, SpanError
from vidoc.watch.detail.core import (
    CROP_EXAMPLE,
    MAX_CELLS,
    Box,
    Cell,
    Crop,
    Instant,
    SpecError,
    check_sheet,
    name,
    parse,
    parse_crop,
    pixels,
    resolve,
    sample,
    span_frames,
)


@pytest.mark.parametrize(
    ("text", "spec"),
    [
        ("0:05", Cell(5, 0)),
        ("1:02:05", Cell(3725, 0)),
        ("0:05-2", Cell(5, 2)),
        ("1:02:05-12", Cell(3725, 12)),
        ("0:17.5", Instant(17_500)),
        ("0:05.0", Instant(5_000)),
        ("1:02.25", Instant(62_250)),
        ("0:17.123", Instant(17_123)),
        ("0:14..0:16", Span(14_000, 16_000)),
        ("0:14.2..0:14.7", Span(14_200, 14_700)),
    ],
)
def test_four_ways_to_say_what_to_take(text: str, spec: object) -> None:
    assert parse(text) == spec


def test_a_cell_and_the_start_of_its_second_are_different_frames() -> None:
    """`0:05` 是那一格（这一秒的最后一帧），`0:05.0` 是 5 秒整那一刻（这一秒的第一帧）。"""
    assert parse("0:05") != parse("0:05.0")


@pytest.mark.parametrize(
    "text",
    [
        "", "17.5", "0:5", "0:60", "1:60:00", "0:05-0", "0:05-", "0:05-x", "0:17.1234",
        "abc", "-0:05", "0:１5",
    ],
)  # fmt: skip
def test_unreadable_specs_say_how_to_write_them(text: str) -> None:
    with pytest.raises(SpecError, match=r"0:05-2.*0:17\.5.*0:14\.\.0:16"):
        parse(text)


@pytest.mark.parametrize(
    ("text", "says"),
    [("0:05-1..0:06", "看不懂，一段时间写成 起..止"), ("0:14..", "看不懂"), ("..0:16", "看不懂"),
     ("0:14...0:16", "看不懂"), ("0:16..0:14", "起点要早于终点"), ("0:14..0:14", "起点要早于终点")],
)  # fmt: skip
def test_a_span_is_read_by_the_shared_timeline(text: str, says: str) -> None:
    """一段时间的写法和 vidoc audio 共用 timeline：同一种说法。"""
    with pytest.raises(SpanError, match=says):
        parse(text)


# 3 秒的视频：第 0 秒两个断点，第 1 秒没有，第 2 秒一个
BREAKS: dict[int, tuple[int, ...]] = {0: (300, 600), 1: (), 2: (2_100,)}
DURATION = 3_000


def test_cells_become_the_time_of_their_frame() -> None:
    assert resolve(Cell(0, 2), BREAKS, DURATION) == Instant(600)
    assert resolve(Cell(2, 1), BREAKS, DURATION) == Instant(2_100)


@pytest.mark.parametrize("breaks", [BREAKS, None])
def test_a_whole_second_is_the_last_moment_of_that_second(
    breaks: dict[int, tuple[int, ...]] | None,
) -> None:
    """主线格是这一秒的最后一帧：取这一秒结束前最后一刻屏幕上的那一帧，就是逐秒浏览留下的那一帧，
    浏览没浏览都一样。"""
    assert resolve(Cell(0, 0), breaks, DURATION) == Instant(999)
    assert resolve(Cell(2, 0), breaks, 2_500) == Instant(2_499)  # 最后一秒不满，取到片尾
    with pytest.raises(SpecError, match="0:03：视频里没有这一秒，只有 0:00 到 0:02"):
        resolve(Cell(3, 0), breaks, DURATION)


def test_both_cells_count_the_seconds_by_the_length_of_the_video() -> None:
    """这一秒在不在视频里，主线格和补充格同一个标准（片长）。画面比音轨短时，片长里最后几秒没有
    画面，逐秒浏览也就没量出断点：补充格说这一秒没有断点，不说视频里没有这一秒。"""
    picture_ends = {0: (300,), 1: ()}  # 画面 2 秒，音轨到 3 秒
    assert resolve(Cell(2, 0), picture_ends, DURATION) == Instant(2_999)
    with pytest.raises(SpecError, match="0:02-1：这一秒没有断点"):
        resolve(Cell(2, 1), picture_ends, DURATION)


def test_break_cells_need_the_browse() -> None:
    with pytest.raises(SpecError, match=r"0:00-1：补充格.*vidoc browse.*0:00\.\.0:01"):
        resolve(Cell(0, 1), None, DURATION)


def test_times_inside_the_video_pass_through() -> None:
    assert resolve(Instant(0), BREAKS, DURATION) == Instant(0)
    assert resolve(Instant(3_000), BREAKS, DURATION) == Instant(3_000)
    assert resolve(Span(2_500, 3_000), BREAKS, DURATION) == Span(2_500, 3_000)


@pytest.mark.parametrize(
    ("spec", "reason"),
    [
        (Cell(3, 0), "0:03：视频里没有这一秒，只有 0:00 到 0:02"),
        (Cell(3, 1), "0:03-1：视频里没有这一秒，只有 0:00 到 0:02"),
        (Cell(1, 1), "0:01-1：这一秒没有断点"),
        (Cell(0, 3), "0:00-3：这一秒只有 2 个断点（0:00-1 到 0:00-2）"),
        (Cell(2, 2), "0:02-2：这一秒只有 1 个断点（0:02-1）"),
        (Instant(3_001), "0:03.001：超过视频时长 0:03.00"),
        (Span(2_500, 3_500), "0:02.50..0:03.50：超过视频时长 0:03.00"),
    ],
)
def test_specs_outside_the_video_say_what_exists(spec: Cell | Instant | Span, reason: str) -> None:
    with pytest.raises(ValueError) as e:
        resolve(spec, BREAKS, DURATION)
    assert str(e.value).startswith(reason)


def test_sample_takes_all_when_few_and_spreads_evenly_when_many() -> None:
    assert sample(5, MAX_CELLS) == [0, 1, 2, 3, 4]
    assert sample(30, 30) == list(range(30))
    for n in (31, 60, 120, 7_201):
        picks = sample(n, 30)
        assert len(picks) == 30
        assert (picks[0], picks[-1]) == (0, n - 1)  # 首尾都取
        gaps = {b - a for a, b in pairwise(picks)}
        assert min(gaps) >= 1 and max(gaps) - min(gaps) <= 1  # 等距


@pytest.mark.parametrize(
    ("text", "crop"),
    [
        ("0.2,0.37,0.91,0.85", Crop(0.2, 0.37, 0.91, 0.85)),
        ("0,0,1,1", Crop(0, 0, 1, 1)),
        (".5,.5,1.0,1", Crop(0.5, 0.5, 1, 1)),
        ("0.1, 0.2, 0.3, 0.4", Crop(0.1, 0.2, 0.3, 0.4)),
    ],
)
def test_crop_is_written_as_fractions_of_the_upright_frame(text: str, crop: Crop) -> None:
    assert parse_crop(text) == crop


@pytest.mark.parametrize(
    "text",
    ["", "0.2,0.3,0.4", "0.2,0.3,0.4,0.5,0.6", "a,b,c,d", "-0.1,0,1,1", "0,0,1.2,1",
     "nan,0,1,1", "0,0,inf,1", "1e-1,0,1,1", "20,37,91,85"],
)  # fmt: skip
def test_unreadable_crops_say_how_to_write_them(text: str) -> None:
    with pytest.raises(SpecError, match=f"--crop.*{CROP_EXAMPLE}"):
        parse_crop(text)


@pytest.mark.parametrize("text", ["0.5,0,0.5,1", "0.6,0,0.4,1", "0,0.9,1,0.1"])
def test_a_crop_has_room_inside(text: str) -> None:
    with pytest.raises(SpecError, match="左要小于右、上要小于下"):
        parse_crop(text)


def test_crop_rounds_outward_to_whole_pixels() -> None:
    assert pixels(Crop(0.2, 0.37, 0.91, 0.85), 1080, 1920) == Box(216, 710, 983, 1632)
    assert pixels(Crop(0, 0, 1, 1), 320, 240) == Box(0, 0, 320, 240)
    # 浮点误差不多算一像素：0.3 × 10 算出来是 3.0000000000000004
    assert pixels(Crop(0.1, 0.1, 0.3, 0.3), 10, 10) == Box(1, 1, 3, 3)
    assert Box(216, 710, 983, 1632).size == (767, 922)


@pytest.mark.parametrize(
    ("spec", "text"),
    [
        (Cell(5, 0), "0:05"),
        (Cell(3725, 12), "1:02:05-12"),
        (Instant(17_500), "0:17.50"),
        (Span(14_000, 16_000), "0:14.00..0:16.00"),
    ],
)
def test_every_spec_writes_back_as_text(spec: Cell | Instant | Span, text: str) -> None:
    """拼成一张时每格标的写法：编号照原样，时间照 timeline 的写法。"""
    assert name(spec) == text


def test_a_sheet_takes_one_to_thirty_single_frames() -> None:
    check_sheet([Cell(5, 0), Instant(17_500), Span(0, 1000)])
    check_sheet([Instant(i) for i in range(MAX_CELLS)])
    with pytest.raises(SpecError, match="最多 30 格"):
        check_sheet([Instant(i) for i in range(MAX_CELLS + 1)])
    with pytest.raises(SpecError, match="没有单帧"):
        check_sheet([Span(0, 1000)])


def test_a_span_lists_its_frames_from_the_recorded_times() -> None:
    """取帧时逐帧记下了开始显示的时间：一段时间里有哪些帧照它算，不用再解一遍。和从原视频解的
    一样：起点那一刻屏幕上的那一帧，加上起止之间开始显示的。"""
    ms = [0, 33, 67, 100, 133]
    assert span_frames(ms, Span(40, 110)) == [33, 67, 100]
    assert span_frames(ms, Span(33, 100)) == [33, 67]
    assert span_frames([33, 67], Span(0, 10)) == [33]  # 早于第一帧：从第一帧起
    assert span_frames(ms, Span(500, 600)) == [133]  # 最后一帧一直显示到结尾
