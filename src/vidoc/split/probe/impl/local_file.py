"""取材的当前实现：本地文件，FFmpeg 能从里面解出画面就收。

不看容器、不看扩展名：MP4、MOV、MKV、WebM、AVI、GIF 都由 FFmpeg 读，不为某种格式单独适配，
也不先转成 MP4（转码费时、掉画质，地图里记的原视频还会变成临时文件）。
"""

from pathlib import Path

import av

from vidoc.split.probe.contract import Source, UnsupportedInput, VideoStream

NAME = "local_file"


def probe(path: Path, fingerprint: str) -> Source:
    if not path.is_file():
        raise UnsupportedInput(f"找不到视频文件：{path}")
    try:
        container = av.open(str(path))
    except av.FFmpegError as e:
        raise UnsupportedInput(f"{path} 解不出画面：不是 FFmpeg 能读的视频文件（{e}）") from e
    with container:
        if not container.streams.video:
            raise UnsupportedInput(f"{path} 里没有视频流（纯音频文件不在处理范围内）")
        stream = container.streams.video[0]
        ctx = stream.codec_context
        if stream.average_rate is None or ctx.width <= 0 or ctx.height <= 0:
            raise UnsupportedInput(f"{path} 的视频流缺少帧率或尺寸信息")
        duration_ms = _duration_ms(container, stream)
        rotation = _rotation(container, stream)
        return Source(
            path=str(path.resolve()),
            fingerprint=fingerprint,
            size_bytes=path.stat().st_size,
            duration_ms=duration_ms,
            video=VideoStream(
                index=stream.index,
                codec=ctx.name,
                width=ctx.width,
                height=ctx.height,
                rotation=rotation,
                avg_fps=float(stream.average_rate),
                frame_count=stream.frames or None,
            ),
            has_audio=bool(container.streams.audio),
        )


def _duration_ms(container: av.container.InputContainer, stream: av.VideoStream) -> int:
    """片长按画面的时钟算：0:00 是画面流的起点，声音比画面早开始的那一段不算进结尾。"""
    origin = float((stream.start_time or 0) * (stream.time_base or 0))
    if container.duration is not None:
        # 容器的起点和时长按最早的一条流算，单位是 AV_TIME_BASE（微秒）
        stop = ((container.start_time or 0) + container.duration) / 1_000_000
        return round((stop - origin) * 1000)
    if stream.duration is not None:  # 画面流自己的长度，本来就从它的起点算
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


def _rotation(container: av.container.InputContainer, stream: av.VideoStream) -> int:
    # 旋转信息挂在帧的显示矩阵上，解第一帧读出来
    for frame in container.decode(stream):
        return int(frame.rotation) % 360
    raise UnsupportedInput(f"{container.name} 解不出画面：视频流里没有一帧能解码")
