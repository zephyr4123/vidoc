"""读原视频：取帧、拼图、还原、看细节都从这里拿画面。

帧号、时间、转正只有这一套算法，几处说的"第几帧""几秒"才对得上。
"""

import bisect
import functools
import logging
import math
from collections.abc import Callable, Generator, Iterator
from contextlib import ExitStack, closing
from dataclasses import dataclass
from fractions import Fraction
from itertools import chain, pairwise
from pathlib import Path

import av
import numpy as np
from av.video.reformatter import VideoReformatter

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


def shown_at[T](
    path: Path, stream_index: int, targets: list[int], convert: Callable[[av.VideoFrame], T]
) -> list[tuple[int, T]]:
    """每个时刻屏幕上的那一帧：它的时间和转换好的画面，按 targets 的顺序给出（可乱序、可重复）。
    早于第一帧给第一帧，晚于最后一帧给最后一帧。

    时刻按先后排好，相邻两刻之间有关键帧就跳过去，没有就接着往下解：解的帧数只取决于要的
    那几刻，不取决于片子多长。跳转只是加速，所以要核对落点：落点不是关键帧、或晚于目标（开放 GOP
    的前导帧解不出来、没有索引的 TS 常落在后一组），就改为从头解，剩下的时刻都接着这一路往后取、
    不再跳，整次最多从头解一遍。关键帧找漏了也只是慢，不会取错。
    """
    wanted = sorted(set(targets))
    keys = _key_times(path, stream_index, wanted[0], wanted[-1]) if len(wanted) > 1 else []
    got: dict[int, tuple[int, T]] = {}
    converted: dict[int, T] = {}  # 几刻落在同一帧上，只转一次
    with ExitStack() as stack:
        container = stack.enter_context(av.open(str(path)))
        stream = _stream(container, stream_index)
        cursor: _Cursor | None = None
        for run in _runs(wanted, keys):
            if cursor is None or cursor.jumped:
                landed = _seek(container, stream, run[0])
                if landed is not None:
                    cursor = _Cursor(landed, jumped=True)
                else:
                    whole = stack.enter_context(closing(frames(path, stream_index)))
                    cursor = _Cursor((Timed(f.ms, f.raw) for f in whole), jumped=False)
            for ms in run:
                frame = cursor.at(ms)
                if frame is None:
                    raise RuntimeError(f"原视频里取不到 {ms} 毫秒的画面：{path}")
                if frame.ms not in converted:
                    converted[frame.ms] = convert(frame.raw)
                got[ms] = (frame.ms, converted[frame.ms])
    return [got[ms] for ms in targets]


def frame_times(path: Path, stream_index: int, start_ms: int, end_ms: int) -> list[int]:
    """start_ms 那一刻屏幕上的那一帧起，到 end_ms 为止，每一帧开始显示的时间，按先后。

    只拆包不解码：时间来自包上的时间戳，和解出的帧用同一套换算，取帧（frames）记下的也是这个数。
    先跳到 start_ms 之前最近的关键帧再拆；落点不是关键帧、或晚于 start_ms（没有索引的 TS 常这样），
    存放在落点之前的帧就会漏，改为从头拆。过了 end_ms 再拆到下一个关键帧为止，开放 GOP 里存放在后、
    显示在前的帧也收得到。预滚帧（时间为负）不显示，不算。
    """
    if start_ms > 0:
        with av.open(str(path)) as container:
            stream = _stream(container, stream_index)
            if _jump(container, stream, start_ms):
                landed, times = _packet_times(container, stream, end_ms)
                if landed is not None and landed <= start_ms:
                    return times
                log.info("拆包的落点不能用（%s），改为从头拆 ms=%d", landed, start_ms)
    with av.open(str(path)) as container:
        return _packet_times(container, _stream(container, stream_index), end_ms)[1]


def upright(
    frame: av.VideoFrame, rotation: int, width: int, height: int, interpolation: str = "AREA"
) -> np.ndarray:
    """缩放到 width × height（转正后的尺寸），按旋转信息转正，返回 RGB 数组。"""
    w, h = (height, width) if rotation % 180 else (width, height)
    arr = _scaler(w, h, interpolation).reformat(
        frame, width=w, height=h, format="rgb24", interpolation=interpolation
    )
    rgb = arr.to_ndarray()
    if rotation == 0:
        return rgb
    return np.ascontiguousarray(np.rot90(rgb, k=rotation // 90), dtype=np.uint8)


def resize(image: np.ndarray, width: int, height: int, interpolation: str = "AREA") -> np.ndarray:
    """把 RGB 数组缩放到 width × height：从转正后的画面裁下一块后，再缩成格子用。"""
    frame = av.VideoFrame.from_ndarray(np.ascontiguousarray(image), format="rgb24")
    return (
        _scaler(width, height, interpolation)
        .reformat(frame, width=width, height=height, format="rgb24", interpolation=interpolation)
        .to_ndarray()
    )


@functools.lru_cache(maxsize=8)
def _scaler(width: int, height: int, interpolation: str) -> VideoReformatter:
    """同一种输出（尺寸、插值）共用一个缩放器。frame.reformat 每次新建一个，连带新建一组缩放
    线程，和取帧时 x264 的线程抢调度：LCK（40 分钟）取帧每帧缩图从 0.12 毫秒涨到 0.96 毫秒。
    输入换了规格，缩放器自己重建，结果和新建的逐字节相同。"""
    return VideoReformatter()


def _stream(container: av.container.InputContainer, stream_index: int) -> av.VideoStream:
    stream = container.streams[stream_index]
    if not isinstance(stream, av.VideoStream):
        raise ValueError(f"流 {stream_index} 不是视频流")
    stream.codec_context.thread_type = "AUTO"
    return stream


class _Cursor:
    """按时间往后走的一路帧：at(ms) 给出 ms 那一刻屏幕上的那一帧，ms 只能往后。

    jumped：这一路是跳转来的，后面隔着关键帧的时刻可以再跳；从头解的一路就一直走下去。
    """

    def __init__(self, decoded: Iterator[Timed], jumped: bool) -> None:
        self.jumped = jumped
        self._decoded = (t for t in decoded if t.ms >= 0)  # 预滚帧不显示
        self._shown = next(self._decoded, None)
        self._ahead = next(self._decoded, None)

    def at(self, ms: int) -> Timed | None:
        while self._ahead is not None and self._ahead.ms <= ms:
            self._shown, self._ahead = self._ahead, next(self._decoded, None)
        return self._shown


def _ms(stream: av.VideoStream, pts: int) -> int:
    """时间戳换成相对视频开头的毫秒：帧和关键帧的包用同一种换算，时间才对得上。"""
    return round(float((pts - (stream.start_time or 0)) * stream.time_base) * 1000)


def _jump(container: av.container.InputContainer, stream: av.VideoStream, ms: int) -> bool:
    """跳到 ms 之前最近的关键帧；跳转失败（容器不支持等）返回 False，位置不变。"""
    target = (stream.start_time or 0) + math.floor(Fraction(ms, 1000) / stream.time_base)
    try:
        container.seek(target, stream=stream, backward=True, any_frame=False)
    except av.FFmpegError as e:
        log.info("跳转失败 ms=%d：%s", ms, e)
        return False
    return True


def _decode(container: av.container.InputContainer, stream: av.VideoStream) -> Generator[Timed]:
    """从当前位置往后解，每帧带上相对视频开头的毫秒（预滚帧为负）。"""
    for frame in container.decode(stream):
        if frame.pts is None:
            raise ValueError("有一帧没有时间戳，无法定位")
        yield Timed(_ms(stream, frame.pts), frame)


def _seek(
    container: av.container.InputContainer, stream: av.VideoStream, ms: int
) -> Iterator[Timed] | None:
    """跳到 ms 之前最近的关键帧；落点能用就返回从落点起的帧，不能用返回 None（调用方从头解）。"""
    if not _jump(container, stream, ms):
        log.info("改为从头解 ms=%d", ms)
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
        _jump(container, stream, start_ms)  # 跳不了就从头拆包，结果一样
        keys = []
        for packet in container.demux(stream):
            if packet.pts is None or not packet.is_keyframe:
                continue
            ms = _ms(stream, packet.pts)
            if ms > end_ms:
                break
            keys.append(ms)
        return sorted(keys)


def _packet_times(
    container: av.container.InputContainer, stream: av.VideoStream, end_ms: int
) -> tuple[int | None, list[int]]:
    """从当前位置往后拆包，到 end_ms 之后的第二个关键帧为止：落点（拆到的第一个包是关键帧时它的
    时间，不是关键帧为空），和不晚于 end_ms 的显示时间，排好去重。"""
    landed: int | None = None
    times = set()
    keys_after = 0
    for n, packet in enumerate(container.demux(stream)):
        if packet.size == 0:
            continue  # 拆到头时的空包
        if packet.pts is None:
            raise ValueError("有一帧没有时间戳，无法定位")
        ms = _ms(stream, packet.pts)
        if n == 0 and packet.is_keyframe:
            landed = ms
        if packet.is_keyframe and ms > end_ms:
            keys_after += 1
            if keys_after == 2:
                break
        if 0 <= ms <= end_ms:
            times.add(ms)
    return landed, sorted(times)


def _runs(wanted: list[int], keys: list[int]) -> list[list[int]]:
    """把排好的时刻分组：相邻两刻之间有关键帧就另起一组（从那里跳过去更近），否则接着解。"""
    runs = [[wanted[0]]]
    for prev, ms in pairwise(wanted):
        if bisect.bisect_right(keys, prev) < bisect.bisect_right(keys, ms):
            runs.append([ms])
        else:
            runs[-1].append(ms)
    return runs
