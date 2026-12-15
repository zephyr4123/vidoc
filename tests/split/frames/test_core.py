from itertools import pairwise

from vidoc.split.frames.core import FrameInfo, SecondPlan, Selector


def select(budget: int, frames: list[tuple[int, int]]) -> list[SecondPlan]:
    """frames: (毫秒, 新增信息量)，帧号按顺序从 0 编。"""
    s = Selector(budget)
    for i, (ms, info) in enumerate(frames):
        s.feed(FrameInfo(index=i, ms=ms, info=info))
    return s.finish()


def steady(seconds: int, fps: int, info: int) -> list[tuple[int, int]]:
    return [(round(i * 1000 / fps), info) for i in range(seconds * fps)]


def test_every_second_keeps_its_last_frame() -> None:
    plans = select(10_000, steady(3, 10, 1))
    assert [(p.id, p.frame, p.ms) for p in plans] == [
        ("0:00", 9, 900),
        ("0:01", 19, 1900),
        ("0:02", 29, 2900),
    ]
    assert all(p.breaks == [] for p in plans)


def test_a_burst_of_new_information_becomes_a_break_of_its_second() -> None:
    frames = steady(2, 10, 1)
    frames[14] = (1400, 500)  # 第 1 秒里一次硬切
    plans = select(100, frames)
    assert plans[1].breaks[0].id == "0:01-1"
    assert (plans[1].breaks[0].frame, plans[1].breaks[0].ms) == (14, 1400)
    assert plans[0].breaks == []


def test_information_between_kept_frames_never_reaches_the_budget() -> None:
    frames = steady(3, 30, 7)  # 匀速动画：信息持续到来
    budget = 50
    plans = select(budget, frames)
    kept = sorted({p.frame for p in plans} | {b.frame for p in plans for b in p.breaks})
    for a, b in pairwise(kept):
        assert sum(info for _, info in frames[a + 1 : b]) < budget


def test_breaks_are_numbered_in_time_order_within_their_second() -> None:
    frames = steady(1, 10, 1)
    for i in (2, 5, 7):
        frames[i] = (frames[i][0], 1000)
    plans = select(100, frames)
    assert [(b.id, b.frame) for b in plans[0].breaks] == [
        ("0:00-1", 2),
        ("0:00-2", 5),
        ("0:00-3", 7),
    ]


def test_last_frame_of_a_second_is_main_not_break() -> None:
    frames = steady(2, 10, 1)
    frames[9] = (900, 1000)  # 第 0 秒最后一帧刚好信息量很大
    plans = select(100, frames)
    assert plans[0].frame == 9
    assert plans[0].breaks == []


def test_a_main_frame_resets_the_budget() -> None:
    # 第 0 秒累积到 90，第 1 秒再来 20：主帧已经把前面的清零，不应触发断点
    frames = [(0, 0), (500, 90), (900, 0), (1100, 20), (1900, 0)]
    plans = select(100, frames)
    assert all(p.breaks == [] for p in plans)


def test_seconds_without_new_frames_reuse_the_frame_still_on_screen() -> None:
    # 可变帧率：1.2 秒之后下一帧在 3.5 秒，第 1、2 秒画面停在 1.2 秒那帧
    frames = [(0, 0), (500, 0), (1200, 0), (3500, 0)]
    plans = select(100, frames)
    assert [(p.id, p.frame) for p in plans] == [("0:00", 1), ("0:01", 2), ("0:02", 2), ("0:03", 3)]


def test_video_starting_late_has_no_seconds_before_its_first_frame() -> None:
    plans = select(100, [(2300, 0), (2800, 0), (3100, 0)])
    assert [p.id for p in plans] == ["0:02", "0:03"]


def test_first_frame_counts_as_new_information() -> None:
    plans = select(100, [(0, 400), (500, 1), (900, 1)])
    assert [b.frame for b in plans[0].breaks] == [0]
