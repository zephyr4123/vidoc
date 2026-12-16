"""声音的当前实现：PyAV 解取材选定的那条音轨（默认的那条），经 FFmpeg 的滤镜对齐时间轴的 0:00，
写成 22050 Hz 单声道 16 位的 WAV；同一次解码顺带按 EBU R128 测整体响度。

- 对齐按每一帧的时间戳：音轨的时间戳先减去时间轴的起点（视频是画面流的起点，音频文件是这条音轨
  自己的起点，MP3 编码器垫在开头的那段由此去掉），再交给 aresample 的时间戳补偿。晚开始的
  在前面补静音，早开始的裁掉开头，中途断档（录屏丢音、拼接）补静音，不到 10 毫秒的抖动不补；
  结尾补齐或裁到片长。一帧都解不出来时整条是静音。
- 立体声取两声道平均；更多声道按 FFmpeg 默认的下混，低音炮（LFE）声道不计入。
- 响度在分出的另一路上测，测的是原始的全部声道（FFmpeg 的 ebur128，按标准给各声道加权），
  不是导出的单声道：单声道只到 11 kHz，两声道并成一路，响度和真峰值都会偏。
- 边解边写，长视频也只占一小块内存。
"""

import math
import os
import wave
from collections.abc import Iterator
from itertools import chain, pairwise
from pathlib import Path

import av
import av.filter

from vidoc.split.sound.contract import Loudness

NAME = "pyav aresample async=1 first_pts=0 s16 mono; ebur128 peak=true"
# R128 的一个测量块：短于它测不出整体响度
_BLOCK_SECONDS = 0.4


def extract(
    video: Path, clock_index: int, audio_index: int, duration_ms: int, rate: int, dest: Path
) -> tuple[int, Loudness | None]:
    """把 video 的第 audio_index 条流（取材选定的音轨）写成 dest，返回采样数（等于片长）和整体响度。
    clock_index：时间轴跟的那条流，它的起点是 0:00。

    先写同目录的临时文件，写完才改名，中断不留半截。
    """
    total = round(duration_ms * rate / 1000)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(f"{dest.name}.{os.getpid()}.part")
    meter = _Meter()
    try:
        with av.open(str(video)) as container, wave.open(str(tmp), "wb") as out:
            out.setnchannels(1)
            out.setsampwidth(2)
            out.setframerate(rate)
            audio = container.streams[audio_index]
            if not isinstance(audio, av.AudioStream) or audio.time_base is None:
                raise RuntimeError(f"{video} 的第 {audio_index} 条流不是能解的音轨")
            clock = container.streams[clock_index]
            # 时间轴的起点换到音轨的时间单位：减掉它，时间戳 0 就是 0:00
            origin = round((clock.start_time or 0) * (clock.time_base or 0) / audio.time_base)
            graph, to_track, to_meter = _graph(audio, rate, total)
            for frame in chain(container.decode(audio), [None]):
                if frame is not None and frame.pts is not None:
                    frame.pts -= origin
                graph.push(frame)  # None 是收尾：让两路把剩下的都吐出来
                # 每推一帧就把两路都取空，否则分路的缓冲会一直涨
                for done in _ready(to_track):
                    out.writeframes(done.to_ndarray().astype("<i2", copy=False).tobytes())
                for done in _ready(to_meter):
                    meter.take(done)
        os.replace(tmp, dest)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return total, meter.result()


def _graph(
    audio: av.AudioStream, rate: int, total: int
) -> tuple[av.filter.Graph, av.filter.context.FilterContext, av.filter.context.FilterContext]:
    """一进两出：一路对齐、重采样成音轨，一路原样进响度表。返回图和两路的出口。"""
    graph = av.filter.Graph()
    source = graph.add_abuffer(template=audio)
    split = graph.add("asplit", "2")
    source.link_to(split)
    track_chain = [
        # 按时间戳补静音、裁掉多出来的；first_pts=0：开头也按时间戳对齐到 0
        graph.add("aresample", f"{rate}:async=1:min_hard_comp=0.01:first_pts=0"),
        graph.add("aformat", "sample_fmts=s16:channel_layouts=mono"),
        graph.add("apad", f"whole_len={total}"),
        graph.add("atrim", f"end_sample={total}"),
        graph.add("abuffersink"),
    ]
    meter_chain = [graph.add("ebur128", "metadata=1:peak=true"), graph.add("abuffersink")]
    split.link_to(track_chain[0], 0)
    split.link_to(meter_chain[0], 1)
    for a, b in [*pairwise(track_chain), *pairwise(meter_chain)]:
        a.link_to(b)
    graph.configure()
    return graph, track_chain[-1], meter_chain[-1]


class _Meter:
    """收 ebur128 逐帧写的结果：整体响度和响度范围取最后一次的（越到后面算进的越多），真峰值
    取各帧各声道的最大值。"""

    def __init__(self) -> None:
        self.seconds = 0.0
        self.integrated = -70.0
        self.range = 0.0
        self.peak = 0.0

    def take(self, frame: av.AudioFrame) -> None:
        # ebur128 原样放过输入的帧：累加的就是原始音轨的时长
        self.seconds += frame.samples / frame.sample_rate
        data = frame.metadata
        if "lavfi.r128.I" in data:
            self.integrated = float(data["lavfi.r128.I"])
            self.range = float(data["lavfi.r128.LRA"])
        for key, value in data.items():
            if key.startswith("lavfi.r128.true_peaks_ch"):
                self.peak = max(self.peak, float(value))

    def result(self) -> Loudness | None:
        """一个测量块（0.4 秒）都没攒够时测不出，为空：ebur128 攒够 0.1 秒就开始写 -70，不能
        当成几乎没有声音。全是数字静音时没有真峰值。"""
        if self.seconds < _BLOCK_SECONDS:
            return None
        peak = round(20 * math.log10(self.peak), 1) if self.peak > 0 else None
        return Loudness(
            integrated_lufs=round(self.integrated, 1),
            range_lu=round(self.range, 1),
            true_peak_dbtp=peak,
        )


def _ready(sink: av.filter.context.FilterContext) -> Iterator[av.AudioFrame]:
    """这一路已经做好的帧：要更多输入（BlockingIOError）或全部做完（EOFError）就停。"""
    while True:
        try:
            frame = sink.pull()
        except (BlockingIOError, EOFError):
            return
        if not isinstance(frame, av.AudioFrame):
            raise RuntimeError(f"滤镜吐出的不是音频帧：{type(frame).__name__}")
        yield frame
