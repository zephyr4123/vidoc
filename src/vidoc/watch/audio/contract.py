"""声音图表的输出：`audio/` 里每分钟的图和逐秒表、放大的一段，和记录它们的 `.state/audio.json`。

和画面同一套分钟编号：`audio/m0000.png` 与主线图 `main/m0000-p*.jpg` 是同一分钟；
放大的一段 `audio/r{起:08d}-{止:08d}` 按毫秒命名，和细节的一段时间同一种写法；标了拍网格的
后面带上网格（`_g112.81-401`），单独转写过的再带上开始听的毫秒数（`_s88800`），两样都有时网格
在前，和细节加了裁剪框一样另存一份。
"""

from typing import Literal

from pydantic import BaseModel

from vidoc.split.sound import contract as sound_contract

FILE = ".state/audio.json"
# 和音轨同一个目录
DIR = sound_contract.DIR
# 纯转写：转写过才有，全片一句一行
SPEECH = f"{DIR}/speech.md"


def minute_files(minute: int) -> tuple[str, str]:
    """第 minute 分钟的图和表（相对视频目录）。"""
    return f"{DIR}/m{minute:04d}.png", f"{DIR}/m{minute:04d}.md"


def zoom_files(start_ms: int, end_ms: int, suffix: str = "") -> tuple[str, str]:
    """放大的一段的图和表：同样的时间段（和同样的拍网格、起点，写在 suffix 里）再跑一次覆盖同一个
    文件。"""
    stem = f"{DIR}/r{start_ms:08d}-{end_ms:08d}{suffix}"
    return f"{stem}.png", f"{stem}.md"


class Minute(BaseModel):
    minute: int
    chart: str
    table: str
    # 这一分钟最响的 10 毫秒从哪开始、多少 dBFS
    loudest_ms: int
    loudest_db: float


class Tempo(BaseModel):
    """全片的一个节拍候选：第 n 拍 = first_ms + n × 60000 / bpm 毫秒。"""

    bpm: float
    first_ms: int
    # 起音的自相关在这个周期上的系数，只在几个候选之间比
    strength: float


class Audio(BaseModel):
    # v2 加了全片的节拍候选；v1 的旧文件由这一步重跑覆盖（代码变了，增量戳就变）
    version: Literal[2] = 2
    minutes: list[Minute]
    # 全片的节拍候选，强的在前；片子不到 10 秒不估为空，起音不成周期是空列表
    tempo: list[Tempo] | None
