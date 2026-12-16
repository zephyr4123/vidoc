"""读原视频：跳到关键帧再解、按要的时刻跳着取，结果必须和从头解一模一样，各种格式都要对。"""

import logging
from contextlib import closing
from itertools import islice

import numpy as np
import pytest

from tests.conftest import MakeVideo
from vidoc import video

_SRC = ["-f", "lavfi", "-i", "testsrc2=size=160x120:rate=15:duration=3"]
_H264 = ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-g", "15"]
_VP9 = ["-c:v", "libvpx-vp9", "-b:v", "100k", "-g", "15"]
CASES = {
    "clip.mov": [*_SRC, *_H264],
    "clip.mkv": [*_SRC, *_H264],
    "clip.webm": [*_SRC, *_VP9],
    # 浏览器录屏常见：头部没写时长、没有索引
    "live.webm": [*_SRC, *_VP9, "-f", "webm", "-cluster_time_limit", "100", "-live", "1"],
    "clip.avi": [*_SRC, "-c:v", "mpeg4", "-g", "15"],
    "clip.gif": _SRC,
    # 开放 GOP：关键帧后面跟着参考上一组的前导帧，跳到这里解不出它们，落点会晚于目标
    "opengop.mp4": [
        *_SRC, "-c:v", "libx264", "-pix_fmt", "yuv420p",
        "-bf", "3", "-x264-params", "open-gop=1:keyint=15",
    ],
}  # fmt: skip


@pytest.mark.parametrize("name", CASES)
def test_seeking_gives_the_same_frames_as_decoding_from_the_start(
    make_video: MakeVideo, name: str, caplog: pytest.LogCaptureFixture
) -> None:
    path = make_video(name, *CASES[name])
    full = [(f.ms, f.raw.to_ndarray(format="rgb24")) for f in video.frames(path, 0)]
    times = [ms for ms, _ in full]
    # 每一帧的时刻、刚过一点点、第一帧之前、最后一帧之后
    targets = sorted({0, *times, *(t + 1 for t in times), times[-1] + 500})
    caplog.set_level(logging.INFO, logger="vidoc.video")
    for target in targets:
        shown = [i for i, ms in enumerate(times) if ms <= target]
        expect = shown[-1] if shown else 0  # 那一刻屏幕上显示的帧；早于第一帧就是第一帧
        with closing(video.frames_from(path, 0, target)) as frames:
            got = [(f.ms, f.raw.to_ndarray(format="rgb24")) for f in islice(frames, 2)]
        assert got[0][0] == times[expect], target
        assert np.array_equal(got[0][1], full[expect][1]), target
        if expect + 1 < len(full):
            assert got[1][0] == times[expect + 1], target  # 后面接着按顺序给
    if name == "opengop.mp4":
        assert "改为从头解" in caplog.text  # 确实走到了落点不可用的情况


@pytest.mark.parametrize("name", CASES)
def test_moments_taken_together_match_decoding_from_the_start(
    make_video: MakeVideo, name: str
) -> None:
    path = make_video(name, *CASES[name])
    full = [(f.ms, f.raw.to_ndarray(format="rgb24")) for f in video.frames(path, 0)]
    times = [ms for ms, _ in full]
    # 跨关键帧的、同一组里挨着的、乱序和重复的、第一帧之前和最后一帧之后的
    targets = [times[-1] + 500, times[3], 0, times[3], times[20] + 1, times[1], times[2]]
    got = video.shown_at(path, 0, targets, lambda raw: raw.to_ndarray(format="rgb24"))
    for target, (ms, image) in zip(targets, got, strict=True):
        shown = [i for i, t in enumerate(times) if t <= target]
        expect = shown[-1] if shown else 0
        assert ms == times[expect], target
        assert np.array_equal(image, full[expect][1]), target


def test_moments_far_apart_jump_and_close_ones_decode_on(
    make_video: MakeVideo, monkeypatch: pytest.MonkeyPatch
) -> None:
    """相邻两刻之间有关键帧就跳过去，从那个关键帧解起；没有就接着往下解。要的几刻散在长片子里，
    解的帧数只看要的那几刻，不看片子多长（第三轮：52 分钟取 30 格，原先把 8.7 万帧全解了）。"""
    path = make_video("clip.mkv", *CASES["clip.mkv"])  # 15 帧/秒，每秒一个关键帧
    starts: list[int] = []
    real = video.frames_from

    def counted(path_: object, stream: int, ms: int) -> object:
        starts.append(ms)
        return real(path_, stream, ms)  # type: ignore[arg-type]

    monkeypatch.setattr(video, "frames_from", counted)
    video.shown_at(path, 0, [100, 200, 1_500, 2_600], lambda raw: None)
    assert starts == [100, 1_500, 2_600]
