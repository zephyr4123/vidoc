"""拼图的输出：`sheets.json` 加 `sheets/` 里的图。

每分钟一张主图（一格一秒）；有断点的秒各挂一张补充图（这一秒的断点帧）。
每个格子都记下编号和位置，下游按编号就能找到 AI 看到的那一格。
"""

from typing import Literal

from pydantic import BaseModel

FILE = "sheets.json"
IMAGE_DIR = "sheets"


def minute_file(minute: int) -> str:
    return f"m{minute:04d}.jpg"


def second_file(second: int) -> str:
    """补充图挂在所属分钟的主图下面：`m0001-s14.jpg` 是主图 m0001 里 1:14 那一格的补充图。"""
    minute, rest = divmod(second, 60)
    return f"{minute_file(minute).removesuffix('.jpg')}-s{rest:02d}.jpg"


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
