"""声音的当前实现：PyAV 解取材选定的那条音轨（默认的那条），经 FFmpeg 的滤镜对齐画面的 0:00，
写成 22050 Hz 单声道 16 位的 WAV。

- 对齐按每一帧的时间戳：音轨的时间戳先减去画面流的起点，再交给 aresample 的时间戳补偿。晚开始的
  在前面补静音，早开始的裁掉开头，中途断档（录屏丢音、拼接）补静音，不到 10 毫秒的抖动不补；
  结尾补齐或裁到片长。一帧都解不出来时整条是静音。
- 立体声取两声道平均；更多声道按 FFmpeg 默认的下混，低音炮（LFE）声道不计入。
- 边解边写，长视频也只占一小块内存。
"""

import os
import wave
from itertools import pairwise
from pathlib import Path

import av
import av.filter

NAME = "pyav aresample async=1 first_pts=0 s16 mono"


def extract(
    video: Path, picture_index: int, audio_index: int, duration_ms: int, rate: int, dest: Path
) -> int:
    """把 video 的第 audio_index 条流（取材选定的音轨）写成 dest，返回采样数（等于片长）。

    先写同目录的临时文件，写完才改名，中断不留半截。
    """
    total = round(duration_ms * rate / 1000)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(f"{dest.name}.{os.getpid()}.part")
    try:
        with av.open(str(video)) as container, wave.open(str(tmp), "wb") as out:
            out.setnchannels(1)
            out.setsampwidth(2)
            out.setframerate(rate)
            audio = container.streams[audio_index]
            if not isinstance(audio, av.AudioStream) or audio.time_base is None:
                raise RuntimeError(f"{video} 的第 {audio_index} 条流不是能解的音轨")
            picture = container.streams[picture_index]
            # 画面流的起点换到音轨的时间单位：减掉它，时间戳 0 就是画面的 0:00
            origin = round((picture.start_time or 0) * (picture.time_base or 0) / audio.time_base)
            graph = _graph(audio, rate, total)
            for frame in container.decode(audio):
                if frame.pts is not None:
                    frame.pts -= origin
                graph.push(frame)
                _drain(graph, out)
            graph.push(None)
            _drain(graph, out)
        os.replace(tmp, dest)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return total


def _graph(audio: av.AudioStream, rate: int, total: int) -> av.filter.Graph:
    graph = av.filter.Graph()
    chain = [
        graph.add_abuffer(template=audio),
        # 按时间戳补静音、裁掉多出来的；first_pts=0：开头也按时间戳对齐到 0
        graph.add("aresample", f"{rate}:async=1:min_hard_comp=0.01:first_pts=0"),
        graph.add("aformat", "sample_fmts=s16:channel_layouts=mono"),
        graph.add("apad", f"whole_len={total}"),
        graph.add("atrim", f"end_sample={total}"),
        graph.add("abuffersink"),
    ]
    for a, b in pairwise(chain):
        a.link_to(b)
    graph.configure()
    return graph


def _drain(graph: av.filter.Graph, out: wave.Wave_write) -> None:
    """把滤镜里已经做好的采样写进 out：要更多输入（BlockingIOError）或全部写完（EOFError）就停。"""
    while True:
        try:
            frame = graph.pull()
        except (BlockingIOError, EOFError):
            return
        out.writeframes(frame.to_ndarray().astype("<i2", copy=False).tobytes())
