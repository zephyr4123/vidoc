"""声音的输出：对齐画面的音轨 `audio/track.wav`，和记录它的 `.state/sound.json`。

音轨是单声道、16 位、22050 Hz，第 0 个采样就是画面的 0:00，长度等于片长。图表、转写、
agent 自己的分析都读这一份，不各解一遍、各用一种采样率；时间天然和画面对上。
整体响度在同一次解码里按 EBU R128 测原始的全部声道，和 ffmpeg 的 ebur128 是同一个数。
"""

from typing import Literal

from pydantic import BaseModel

FILE = ".state/sound.json"
# 声音的产物都在这个目录：音轨是这一步的，图表由 watch/audio 画在旁边
DIR = "audio"
TRACK = f"{DIR}/track.wav"
RATE = 22_050


class Loudness(BaseModel):
    # 整体响度（LUFS）：全被门限挡掉（几乎没有声音）时按 R128 记作 -70
    integrated_lufs: float
    # 响度范围（LU）
    range_lu: float
    # 真峰值（dBTP）；全是数字静音时为空
    true_peak_dbtp: float | None


class Sound(BaseModel):
    version: Literal[2] = 2
    # 音轨的位置，相对视频目录
    track: str
    rate: int
    samples: int
    # 一个测量块（0.4 秒）都不到时测不出，为空
    loudness: Loudness | None
