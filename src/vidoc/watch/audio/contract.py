"""声音图表的输出：`audio/` 里每分钟的图和逐秒表、放大的一段，和记录它们的 `.state/audio.json`。

和画面同一套分钟编号：`audio/m0000.png` 与主线图 `main/m0000-p*.jpg` 是同一分钟；
放大的一段 `audio/r{起:08d}-{止:08d}` 按毫秒命名，和细节的一段时间同一种写法。
"""

from typing import Literal

from pydantic import BaseModel

from vidoc.split.sound import contract as sound_contract

FILE = ".state/audio.json"
# 和音轨同一个目录
DIR = sound_contract.DIR


def minute_files(minute: int) -> tuple[str, str]:
    """第 minute 分钟的图和表（相对视频目录）。"""
    return f"{DIR}/m{minute:04d}.png", f"{DIR}/m{minute:04d}.md"


def zoom_files(start_ms: int, end_ms: int) -> tuple[str, str]:
    """放大的一段的图和表：同样的时间段再跑一次覆盖同一个文件。"""
    stem = f"{DIR}/r{start_ms:08d}-{end_ms:08d}"
    return f"{stem}.png", f"{stem}.md"


class Minute(BaseModel):
    minute: int
    chart: str
    table: str
    # 这一分钟最响的 10 毫秒从哪开始、多少 dBFS
    loudest_ms: int
    loudest_db: float


class Speech(BaseModel):
    engine: str
    language: str | None
    sentences: int


class Audio(BaseModel):
    version: Literal[1] = 1
    minutes: list[Minute]
    # 没转写过是 None
    speech: Speech | None
