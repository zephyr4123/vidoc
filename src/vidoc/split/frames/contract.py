"""取帧的输出：`.state/frames.json`，记下留哪些帧、各归哪一秒。断点挂在所属的秒下面。
另存一份逐帧的显示时间和新增信息 `.state/info.json`：声音图表拿它画画面变化，
细节拿它算一段时间里有哪些帧。

只记帧号和时间，不存图：要画面的步骤按帧号从原视频取。
"""

from typing import Literal

from pydantic import BaseModel

FILE = ".state/frames.json"
# 单独一个文件：拼图、单帧、还原每次读 frames.json 时不必带上逐帧的数
INFO_FILE = ".state/info.json"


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


class Info(BaseModel):
    """逐帧的新增信息：第 i 帧（解码顺序）从 ms[i] 毫秒起显示，带来 info[i] 字节的新增信息。"""

    version: Literal[1] = 1
    meter: str
    ms: list[int]
    info: list[int]
