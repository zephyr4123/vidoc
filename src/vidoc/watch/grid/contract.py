"""拼图的输出：主线图 `main/`、补充图 `extra/`，以及 `.state/sheets.json` 里每张图、每一格的位置。

- 主线图：一格一秒（这一秒的最后一帧），按分钟分张。`main/m0000-p1.jpg` 是第 0 分钟第 1 张。
- 补充图：一秒一张，只在这一秒里画面又变过时才有，格子是这一秒的断点帧。
  `extra/m0000/s05.jpg` 是 0:05 这一秒的补充图。

每个格子都记下编号、帧号和位置，下游按编号就能找到 AI 看到的那一格。
"""

from typing import Literal

from pydantic import BaseModel

FILE = ".state/sheets.json"
MAIN_DIR = "main"
EXTRA_DIR = "extra"


def main_file(minute: int, page: int) -> str:
    return f"{MAIN_DIR}/m{minute:04d}-p{page}.jpg"


def extra_file(second: int) -> str:
    minute, rest = divmod(second, 60)
    return f"{EXTRA_DIR}/m{minute:04d}/s{rest:02d}.jpg"


class Cell(BaseModel):
    id: str
    frame: int
    ms: int
    # 画面在图上的位置（不含上方的标签栏）
    x: int
    y: int
    w: int
    h: int


class MainSheet(BaseModel):
    """主线图：第 minute 分钟的第 page 张（从 1 起），一格一秒。"""

    file: str
    minute: int
    page: int
    width: int
    height: int
    tokens: int
    cells: list[Cell]


class ExtraSheet(BaseModel):
    """补充图：只属于 second 这一秒，格子是这一秒的断点帧，按时间先后排。"""

    file: str
    minute: int
    # 所属秒的编号，如 "0:05"
    second: str
    width: int
    height: int
    tokens: int
    cells: list[Cell]


class Sheets(BaseModel):
    version: Literal[2] = 2
    max_edge: int
    max_pixels: int
    main: list[MainSheet]
    extra: list[ExtraSheet]
    tokens: int
