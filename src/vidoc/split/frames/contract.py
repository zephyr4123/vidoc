"""取帧的输出：`frames.json` 加 `frames/` 里的原图。断点挂在所属的秒下面。"""

from typing import Literal

from pydantic import BaseModel

FILE = "frames.json"
IMAGE_DIR = "frames"


def image_name(frame: int) -> str:
    # 用帧号命名：同一秒里的多帧不会互相覆盖
    return f"f{frame:07d}.jpg"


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
    # 原图尺寸（已按旋转信息转正）
    width: int
    height: int
    seconds: list[Second]
