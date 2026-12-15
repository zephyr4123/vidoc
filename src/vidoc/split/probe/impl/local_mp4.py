"""取材的当前实现：本地 MP4。按文件内容判断容器，不看扩展名。"""

from pathlib import Path

import av

from vidoc.split.probe.contract import Source, UnsupportedInput, VideoStream

# QuickTime（.mov）和 MP4 同属 ISO 基础媒体格式，解码器不分；只能看 ftyp 的主品牌
_MOV_BRAND = b"qt  "


def probe(path: Path, fingerprint: str) -> Source:
    if not path.is_file():
        raise UnsupportedInput(f"找不到视频文件：{path}")
    _require_mp4_container(path)
    try:
        container = av.open(str(path))
    except av.FFmpegError as e:
        raise UnsupportedInput(f"{path} 不是能解码的 MP4：{e}") from e
    with container:
        if not container.streams.video:
            raise UnsupportedInput(f"{path} 里没有视频流（纯音频文件不在处理范围内）")
        stream = container.streams.video[0]
        ctx = stream.codec_context
        if stream.average_rate is None or ctx.width <= 0 or ctx.height <= 0:
            raise UnsupportedInput(f"{path} 的视频流缺少帧率或尺寸信息")
        if container.duration is not None:
            duration_ms = round(container.duration / 1000)  # AV_TIME_BASE 是微秒
        elif stream.duration is not None:
            duration_ms = round(float(stream.duration * stream.time_base) * 1000)
        else:
            raise UnsupportedInput(f"{path} 读不出时长")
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
                rotation=_rotation(container, stream.index),
                avg_fps=float(stream.average_rate),
                frame_count=stream.frames or None,
            ),
            has_audio=bool(container.streams.audio),
        )


def _require_mp4_container(path: Path) -> None:
    with path.open("rb") as f:
        head = f.read(12)
    if len(head) < 12 or head[4:8] != b"ftyp":
        raise UnsupportedInput(f"{path} 不是 MP4 文件（开头没有 ftyp 盒）")
    if head[8:12] == _MOV_BRAND:
        raise UnsupportedInput(f"{path} 是 QuickTime（MOV）容器，不是 MP4")


def _rotation(container: av.container.InputContainer, index: int) -> int:
    # 旋转信息挂在帧的显示矩阵上，解第一帧读出来
    for frame in container.decode(video=index):
        return int(frame.rotation) % 360
    raise UnsupportedInput("视频流里解不出任何一帧")
