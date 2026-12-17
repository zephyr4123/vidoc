"""取材的输出：`.state/source.json`，记录原文件（视频或音频）是什么、能不能处理。"""

from typing import Literal

from pydantic import BaseModel

FILE = ".state/source.json"


class UnsupportedInput(Exception):
    """输入不符合要求（需求文档第 2 节）：直接报错，不尝试修复或转换。"""


class VideoStream(BaseModel):
    index: int
    # 编码名，和 ffprobe 的 codec_name 一样（h264、hevc），不是 FFmpeg 选来解它的解码器
    codec: str
    # 编码档次（High、Main 10……）；编码器没写为空
    profile: str | None
    width: int
    height: int
    # 显示时需要顺时针转的角度；取帧时按它转正
    rotation: int
    avg_fps: float
    frame_count: int | None
    # 比特/秒；容器没写为空（WebM 常见）
    bit_rate: int | None
    # 解出的第一帧：像素格式（FFmpeg 的名字，如 yuv420p、yuv420p10le）和每个分量的位数
    pixel_format: str
    bit_depth: int
    # 色彩的标记，没标为空：范围是有限（电视范围）还是全范围；色域和传递特性用 FFmpeg 的枚举名
    # （BT709、BT2020；ARIB_STD_B67 是 HLG，SMPTE2084 是 PQ）
    color_range: Literal["limited", "full"] | None
    primaries: str | None
    transfer: str | None

    @property
    def upright(self) -> tuple[int, int]:
        """转正后的宽高：要转 90° 或 270° 的，宽高对调。"""
        return (self.height, self.width) if self.rotation % 180 else (self.width, self.height)


class AudioStream(BaseModel):
    index: int
    # 编码名，和 ffprobe 的 codec_name 一样（aac、mp3；不是解码器名 mp3float）；FFmpeg 不认识、
    # 解不了的编码（如 iPhone 的空间音频 APAC）为空，下面也都为空
    codec: str | None
    profile: str | None
    rate: int | None
    channels: int | None
    # 声道布局（mono、stereo、5.1……）
    layout: str | None
    bit_rate: int | None
    # 语言代码；没标或标了 und 为空
    language: str | None


class SubtitleStream(BaseModel):
    codec: str | None
    language: str | None


class Source(BaseModel):
    version: Literal[2] = 2
    path: str
    fingerprint: str
    size_bytes: int
    duration_ms: int
    # 容器格式：MOV、MP4 一族按文件声明的品牌写（MP4、QuickTime MOV、M4A……），其他用 FFmpeg 的
    # 全名（Matroska / WebM……）
    container: str
    # 画面；音频文件（含带封面的 MP3、M4A）为空，时间轴跟着音轨走
    video: VideoStream | None
    # 全部音轨，按流的顺序
    audio: list[AudioStream]
    # vidoc 用的那条音轨的流序号：有几条时用标了默认的那条，和播放器、ffmpeg 一样；没有音轨为空
    sound_index: int | None
    subtitles: list[SubtitleStream]

    @property
    def has_audio(self) -> bool:
        return self.sound_index is not None

    @property
    def has_picture(self) -> bool:
        return self.video is not None

    def picture(self) -> VideoStream:
        """要画面的步骤用：音频文件在取材之后就被流程拦下，到不了这些步骤。"""
        if self.video is None:
            raise RuntimeError(f"{self.path} 没有画面：调用方应先看 source.has_picture")
        return self.video
