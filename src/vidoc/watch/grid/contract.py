"""拼图的输出：`sheets.json` 加 `sheets/` 里的图。

每分钟的主图一格一秒，一张放不下就分成几张；有断点的秒各挂一张补充图（这一秒的断点帧）。
每个格子都记下编号和位置，下游按编号就能找到 AI 看到的那一格。
"""

from typing import Literal

from pydantic import BaseModel

FILE = "sheets.json"
IMAGE_DIR = "sheets"


def main_file(minute: int, page: int) -> str:
    """`m0001-p2.jpg` 是第 1 分钟主图的第 2 张。"""
    return f"m{minute:04d}-p{page}.jpg"


def second_file(second: int) -> str:
    """补充图挂在所属分钟下面：`m0001-s14.jpg` 是 1:14 那一格的补充图。"""
    minute, rest = divmod(second, 60)
    return f"m{minute:04d}-s{rest:02d}.jpg"


class Cell(BaseModel):
    id: str
    frame: int
    ms: int
    x: int
    y: int
    w: int
    h: int


class Sheet(BaseModel):
    kind: Literal["minute", "second"]
    # minute：分钟序号；second：秒序号
    index: int
    # 主图是这一分钟的第几张，从 1 起；补充图没有页
    page: int | None = None
    file: str
    width: int
    height: int
    tokens: int
    cells: list[Cell]


class Sheets(BaseModel):
    version: Literal[1] = 1
    max_edge: int
    max_pixels: int
    sheets: list[Sheet]
    tokens: int
