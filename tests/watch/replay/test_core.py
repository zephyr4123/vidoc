import pytest

from vidoc.watch.replay.core import Holder, claude_tokens, worst


def test_each_moment_shows_the_latest_kept_frame_not_after_it() -> None:
    h = Holder([(900, "a"), (1400, "b"), (1900, "c")])
    assert [h.at(ms) for ms in (950, 1399, 1400, 1899, 5000)] == ["a", "a", "b", "b", "c"]


def test_before_the_first_kept_frame_the_first_one_is_shown() -> None:
    h = Holder([(900, "a"), (1900, "b")])
    assert h.at(0) == "a"


def test_holder_needs_kept_frames() -> None:
    with pytest.raises(ValueError):
        Holder([])


def test_worst_moments_are_lowest_scores_spread_apart() -> None:
    scores = [(0, 0.9), (100, 0.2), (200, 0.1), (1500, 0.5), (3000, 0.3), (3100, 0.95)]
    assert worst(scores, k=2, min_gap_ms=1000) == [200, 3000]


def test_worst_returns_fewer_when_not_enough_distinct_moments() -> None:
    assert worst([(0, 0.1), (10, 0.2)], k=5, min_gap_ms=1000) == [0]


def test_claude_tokens_follow_pixel_area() -> None:
    """评测用：按 Claude 文档的图片计费估算，宽 × 高 ÷ 750，向上取整。"""
    assert claude_tokens(750, 1) == 1
    assert claude_tokens(1000, 1000) == 1334
