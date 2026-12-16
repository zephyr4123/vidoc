"""读原视频：取帧、拼图、还原、看细节都从这里拿画面。

帧号、时间、转正只有这一套算法，几处说的"第几帧""几秒"才对得上。
"""

import bisect
import logging
import math
from collections.abc import Callable, Generator, Iterator
from contextlib import closing
from dataclasses import dataclass
from fractions import Fraction
from itertools import chain, pairwise
from pathlib import Path

import av
import numpy as np

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Frame:
    # 解码顺序的帧号，被裁掉的预滚帧也占号；frames.json、sheets.json 里的帧号就是它
    index: int
    # 相对视频开头的毫秒
    ms: int
    raw: av.VideoFrame


@dataclass(frozen=True)
class Timed:
    """跳到中间解出的帧：不是从头数的，没有帧号，只有时间。"""

    ms: int
    raw: av.VideoFrame


def frames(path: Path, stream_index: int) -> Generator[Frame]:
    """按顺序给出要显示的帧；编辑列表裁掉的预滚帧（时间为负）不给出。"""
    with av.open(str(path)) as container:
        stream = _stream(container, stream_index)
        for index, t in enumerate(_decode(container, stream)):
            if t.ms >= 0:
                yield Frame(index, t.ms, t.raw)


def frames_from(path: Path, stream_index: int, ms: int) -> Generator[Timed]:
    """从 ms 那一刻屏幕上显示的那一帧起，按顺序给出帧；ms 早于第一帧就从第一帧起。

    先跳到 ms 之前最近的关键帧再往后解，不用从头解。跳转只是加速，所以要核对落点：
    第一帧不是关键帧、或晚于 ms（开放 GOP 的前导帧解不出来时会这样），就改为从头解，结果一样。
    """
    with av.open(str(path)) as container:
        stream = _stream(container, stream_index)
        landed = _seek(container, stream, ms)
        if landed is not None:
            yield from _shown_from(landed, ms)
            return
    yield from _shown_from((Timed(f.ms, f.raw) for f in frames(path, stream_index)), ms)


def shown_at[T](
    path: Path, stream_index: int, targets: list[int], convert: Callable[[av.VideoFrame], T]
) -> list[tuple[int, T]]:
    """每个时刻屏幕上的那一帧：它的时间和转换好的画面，按 targets 的顺序给出（可乱序、可重复）。

    时刻按先后排好，相邻两刻之间有关键帧就跳过去，没有就接着往下解：解的帧数只取决于要的
    那几刻，不取决于片子多长。每次跳转都经 frames_from 核对落点，关键帧找漏了也只是慢，不会取错。
    """
    wanted = sorted(set(targets))
    keys = _key_times(path, stream_index, wanted[0], wanted[-1]) if len(wanted) > 1 else []
    got: dict[int, tuple[int, T]] = {}
    converted: dict[int, T] = {}  # 几刻落在同一帧上，只转一次
    for run in _runs(wanted, keys):
        with closing(frames_from(path, stream_index, run[0])) as decoded:
            frame = next(decoded, None)
            if frame is None:
                raise RuntimeError(f"原视频里取不到 {run[0]} 毫秒的画面：{path}")
            ahead = next(decoded, None)
            for ms in run:
                while ahead is not None and ahead.ms <= ms:
                    frame, ahead = ahead, next(decoded, None)
                if frame.ms not in converted:
                    converted[frame.ms] = convert(frame.raw)
                got[ms] = (frame.ms, converted[frame.ms])
    return [got[ms] for ms in targets]


def upright(
    frame: av.VideoFrame, rotation: int, width: int, height: int, interpolation: str = "AREA"
) -> np.ndarray:
    """缩放到 width × height（转正后的尺寸），按旋转信息转正，返回 RGB 数组。"""
    w, h = (height, width) if rotation % 180 else (width, height)
    arr = frame.reformat(width=w, height=h, format="rgb24", interpolation=interpolation)
    rgb = arr.to_ndarray()
    if rotation == 0:
        return rgb
    return np.ascontiguousarray(np.rot90(rgb, k=rotation // 90), dtype=np.uint8)


def resize(image: np.ndarray, width: int, height: int, interpolation: str = "AREA") -> np.ndarray:
    """把 RGB 数组缩放到 width × height：从转正后的画面裁下一块后，再缩成格子用。"""
    frame = av.VideoFrame.from_ndarray(np.ascontiguousarray(image), format="rgb24")
    return frame.reformat(
        width=width, height=height, format="rgb24", interpolation=interpolation
    ).to_ndarray()


def _stream(container: av.container.InputContainer, stream_index: int) -> av.VideoStream:
    stream = container.streams[stream_index]
    if not isinstance(stream, av.VideoStream):
        raise ValueError(f"流 {stream_index} 不是视频流")
    stream.codec_context.thread_type = "AUTO"
    return stream


def _decode(container: av.container.InputContainer, stream: av.VideoStream) -> Generator[Timed]:
    """从当前位置往后解，每帧带上相对视频开头的毫秒（预滚帧为负）。"""
    start = stream.start_time or 0
    for frame in container.decode(stream):
        if frame.pts is None:
            raise ValueError("有一帧没有时间戳，无法定位")
        yield Timed(round(float((frame.pts - start) * stream.time_base) * 1000), frame)


def _seek(
    container: av.container.InputContainer, stream: av.VideoStream, ms: int
) -> Iterator[Timed] | None:
    """跳到 ms 之前最近的关键帧；落点能用就返回从落点起的帧，不能用返回 None。"""
    target = (stream.start_time or 0) + math.floor(Fraction(ms, 1000) / stream.time_base)
    try:
        container.seek(target, stream=stream, backward=True, any_frame=False)
    except av.FFmpegError as e:
        log.info("跳转失败，改为从头解 ms=%d：%s", ms, e)
        return None
    decoded = _decode(container, stream)
    first = next(decoded, None)
    if first is None or not first.raw.key_frame or first.ms > ms:
        landing = "没有帧" if first is None else f"落在 {first.ms}ms，关键帧={first.raw.key_frame}"
        log.info("跳转落点不能用（%s），改为从头解 ms=%d", landing, ms)
        return None
    return chain([first], decoded)


def _key_times(path: Path, stream_index: int, start_ms: int, end_ms: int) -> list[int]:
    """start_ms 到 end_ms 之间关键帧的时间：只拆包不解码，52 分钟的课 0.2 秒。"""
    with av.open(str(path)) as container:
        stream = _stream(container, stream_index)
        start = stream.start_time or 0
        target = start + math.floor(Fraction(start_ms, 1000) / stream.time_base)
        try:
            container.seek(target, stream=stream, backward=True, any_frame=False)
        except av.FFmpegError as e:
            log.info("找关键帧时跳转失败，从头拆包：%s", e)
        keys = []
        for packet in container.demux(stream):
            if packet.pts is None or not packet.is_keyframe:
                continue
            ms = round(float((packet.pts - start) * stream.time_base) * 1000)
            if ms > end_ms:
                break
            keys.append(ms)
        return sorted(keys)


def _runs(wanted: list[int], keys: list[int]) -> list[list[int]]:
    """把排好的时刻分组：相邻两刻之间有关键帧就另起一组（从那里跳过去更近），否则接着解。"""
    runs = [[wanted[0]]]
    for prev, ms in pairwise(wanted):
        if bisect.bisect_right(keys, prev) < bisect.bisect_right(keys, ms):
            runs.append([ms])
        else:
            runs[-1].append(ms)
    return runs


def _shown_from(decoded: Iterator[Timed], ms: int) -> Generator[Timed]:
    """跳过预滚帧和 ms 之前就被换掉的帧，从 ms 那一刻显示的那一帧起给出。"""
    shown: Timed | None = None
    for t in decoded:
        if t.ms < 0:
            continue
        if t.ms <= ms:
            shown = t  # 还没到 ms：先记着，后面有更晚的就换掉
            continue
        if shown is not None:
            yield shown
            shown = None
        yield t
    if shown is not None:
        yield shown  # ms 在最后一帧之后：最后一帧一直显示到结尾
