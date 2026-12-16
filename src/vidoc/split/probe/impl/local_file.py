"""取材的当前实现：本地文件，FFmpeg 能从里面解出画面或声音就收。

收不收不看容器、不看扩展名：MP4、MOV、MKV、WebM、AVI、GIF，MP3、WAV、M4A、FLAC 都由 FFmpeg 读，
不为某种格式单独适配，也不先转成 MP4（转码费时、掉画质，地图里记的原视频还会变成临时文件）。只有
格式名一项：MOV、MP4 一族按文件声明的品牌写（FFmpeg 的全名一律是 QuickTime / MOV），其他用
FFmpeg 的全名。

时间轴跟着画面走：0:00 是画面流的起点，片长按它量。音频文件没有画面，跟着音轨走。
"""

from enum import IntEnum
from pathlib import Path

import av
from av.stream import Disposition
from av.video.reformatter import ColorPrimaries, ColorTrc

from vidoc.split.probe.contract import (
    AudioStream,
    Source,
    SubtitleStream,
    UnsupportedInput,
    VideoStream,
)

NAME = "local_file"
# FFmpeg 的色彩范围：1 是有限范围（电视范围），2 是全范围；0 是没标
_RANGES = {1: "limited", 2: "full"}
# 色域、传递特性里表示"没标"的值：保留值 0、未指定 2、保留值 3（两种枚举相同）
_UNTAGGED = {0, 2, 3}
# FFmpeg 用同一个解复用器（mov,mp4,m4a,3gp,3g2,mj2）读这一族，它的全名永远是"QuickTime / MOV"：
# 这一族按文件开头自己声明的品牌（ftyp 的 major_brand）写名字
_MOV_DEMUXER = "mov"
_BRANDS = {
    "qt": "QuickTime MOV",
    "M4A": "M4A",
    "M4V": "M4V",
    **dict.fromkeys(("isom", *(f"iso{n}" for n in range(2, 10)), "mp41", "mp42", "avc1"), "MP4"),
}
_BRAND_FAMILIES = {"3gp": "3GP", "3g2": "3G2"}


def probe(path: Path, fingerprint: str) -> Source:
    if not path.is_file():
        raise UnsupportedInput(f"找不到文件：{path}")
    try:
        container = av.open(str(path))
    except av.FFmpegError as e:
        raise UnsupportedInput(f"{path} 不是 FFmpeg 能读的视频或音频文件（{e}）") from e
    with container:
        # 封面（MP3、M4A 里常见）在 FFmpeg 里也是一条视频流，只有一张图，不算画面
        picture = next(
            (v for v in container.streams.video if not v.disposition & Disposition.attached_pic),
            None,
        )
        sound = container.streams.best("audio")
        clock = picture if picture is not None else sound
        if clock is None:
            raise UnsupportedInput(f"{path} 没有画面也没有音轨")
        return Source(
            path=str(path.resolve()),
            fingerprint=fingerprint,
            size_bytes=path.stat().st_size,
            duration_ms=_duration_ms(container, clock),
            container=_container(container),
            video=_video(container, picture) if picture is not None else None,
            audio=[_audio(a) for a in container.streams.audio],
            sound_index=sound.index if sound is not None else None,
            subtitles=[
                SubtitleStream(
                    codec=s.codec_context.codec.canonical_name if s.codec_context else None,
                    language=_language(s),
                )
                for s in container.streams.subtitles
            ],
        )


def mov_family(brand: str | None) -> str:
    """MOV、MP4 这一族的名字：按文件声明的品牌（四个字符，短的补空格）写；认不出的品牌原样写出来，
    不猜。ISO 标准要求 MP4 一族声明品牌，不声明的只有老式 QuickTime 文件。"""
    if brand is None:
        return _BRANDS["qt"]
    brand = brand.strip()
    if not brand or not brand.isascii() or not brand.isprintable():
        # 有品牌这一栏却是空的、乱码（文件损坏）：不当成老式 QuickTime，也不把乱码写进地图
        return "QuickTime / MP4 一族（品牌读不出）"
    named = _BRANDS.get(brand) or _BRAND_FAMILIES.get(brand[:3])
    return named or f"QuickTime / MP4 一族（品牌 {brand}）"


def _container(container: av.container.InputContainer) -> str:
    """容器的名字：MOV、MP4 一族按品牌写，其他用 FFmpeg 的全名（Matroska / WebM……）。"""
    form = container.format
    if _MOV_DEMUXER in form.name.split(","):
        return mov_family(container.metadata.get("major_brand"))
    return form.long_name or form.name


def _video(container: av.container.InputContainer, stream: av.VideoStream) -> VideoStream:
    ctx = stream.codec_context
    if stream.average_rate is None or ctx.width <= 0 or ctx.height <= 0:
        raise UnsupportedInput(f"{container.name} 的视频流缺少帧率或尺寸信息")
    first = _first_frame(container, stream)
    return VideoStream(
        index=stream.index,
        codec=ctx.codec.canonical_name,
        profile=ctx.profile,
        width=ctx.width,
        height=ctx.height,
        rotation=int(first.rotation) % 360,
        avg_fps=float(stream.average_rate),
        frame_count=stream.frames or None,
        bit_rate=ctx.bit_rate or None,
        pixel_format=first.format.name,
        bit_depth=max(c.bits for c in first.format.components),
        color_range=_RANGES.get(first.color_range),
        primaries=_tag(ColorPrimaries, first.color_primaries),
        transfer=_tag(ColorTrc, first.color_trc),
    )


def _duration_ms(container: av.container.InputContainer, stream: av.stream.Stream) -> int:
    """片长按时间轴跟的那条流（clock）算：0:00 是它的起点，别的流比它早开始的那一段不算进结尾。"""
    origin = float((stream.start_time or 0) * (stream.time_base or 0))
    if container.duration is not None:
        # 容器的起点和时长按最早的一条流算，单位是 AV_TIME_BASE（微秒）
        stop = ((container.start_time or 0) + container.duration) / 1_000_000
        return round((stop - origin) * 1000)
    if stream.duration is not None:  # 这条流自己的长度，本来就从它的起点算
        return round(float(stream.duration * stream.time_base) * 1000)
    # 头部没写时长（浏览器录屏的 WebM 常见）：扫一遍数据包，取最后一帧结束的时刻；只解包、不解码
    end = None
    for packet in container.demux(stream):
        if packet.pts is not None:
            last = packet.pts + (packet.duration or 0)
            end = last if end is None else max(end, last)
    container.seek(0)
    if end is None or stream.time_base is None:
        raise UnsupportedInput(f"{container.name} 读不出时长：头部没写，数据包也没有时间戳")
    return round((float(end * stream.time_base) - origin) * 1000)


def _first_frame(container: av.container.InputContainer, stream: av.VideoStream) -> av.VideoFrame:
    """旋转、像素格式、色彩标记都挂在解出的帧上：解第一帧读出来。"""
    for frame in container.decode(stream):
        return frame
    raise UnsupportedInput(f"{container.name} 解不出画面：视频流里没有一帧能解码")


def _tag(kind: type[IntEnum], value: int) -> str | None:
    if value in _UNTAGGED:
        return None
    try:
        return kind(value).name
    except ValueError:  # 比当前 PyAV 认得的更新的标记：照原样记下数值，不丢也不猜
        return str(value)


def _audio(stream: av.AudioStream) -> AudioStream:
    ctx = stream.codec_context
    if ctx is None:  # FFmpeg 不认识这种编码，只知道有这么一条
        return AudioStream(
            index=stream.index, codec=None, profile=None, rate=None, channels=None, layout=None,
            bit_rate=None, language=_language(stream),
        )  # fmt: skip
    return AudioStream(
        index=stream.index,
        codec=ctx.codec.canonical_name,
        profile=ctx.profile,
        rate=ctx.sample_rate,
        channels=ctx.channels,
        layout=ctx.layout.name,
        bit_rate=ctx.bit_rate or None,
        language=_language(stream),
    )


def _language(stream: av.stream.Stream) -> str | None:
    """und（未确定）和没标一样，记为空。"""
    language = stream.metadata.get("language")
    return None if language in (None, "", "und") else language
