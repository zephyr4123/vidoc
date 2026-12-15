"""取帧的输出：`.vidoc/frames.json`，记下留哪些帧、各归哪一秒。断点挂在所属的秒下面。

只记帧号和时间，不存图：要画面的步骤按帧号从原视频取。
"""

from typing import Literal

from pydantic import BaseModel

FILE = ".vidoc/frames.json"


class Params(BaseModel):
    budget: int
    meter: str
    analysis_width: int
    analysis_height: int


class Break(BaseModel):
    id: str
    frame: int
    ms: int
    info: int


class Second(BaseModel):
    id: str
    second: int
    frame: int
    ms: int
    info: int
    breaks: list[Break]


class Frames(BaseModel):
    version: Literal[1] = 1
    params: Params
    frame_count: int
    # 原视频画面尺寸（已按旋转信息转正）
    width: int
    height: int
    seconds: list[Second]
