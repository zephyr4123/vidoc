"""取材的输出：`.state/source.json`，记录原视频是什么、能不能处理。"""

from typing import Literal

from pydantic import BaseModel

FILE = ".state/source.json"


class UnsupportedInput(Exception):
    """输入不符合要求（需求文档第 2 节）：直接报错，不尝试修复或转换。"""


class VideoStream(BaseModel):
    index: int
    codec: str
    width: int
    height: int
    # 显示时需要顺时针转的角度；取帧时按它转正
    rotation: int
    avg_fps: float
    frame_count: int | None


class Source(BaseModel):
    version: Literal[1] = 1
    path: str
    fingerprint: str
    size_bytes: int
    duration_ms: int
    video: VideoStream
    has_audio: bool
