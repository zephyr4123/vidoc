"""声音的输出：对齐画面的音轨 `audio/track.wav`，和记录它的 `.state/sound.json`。

音轨是单声道、16 位、22050 Hz，第 0 个采样就是画面的 0:00，长度等于片长。图表、转写、
agent 自己的分析都读这一份，不各解一遍、各用一种采样率；时间天然和画面对上。
"""

from typing import Literal

from pydantic import BaseModel

FILE = ".state/sound.json"
TRACK = "audio/track.wav"
RATE = 22_050


class NoAudio(Exception):
    """视频里没有音轨：没有声音可分析，这不是错误。"""


class Sound(BaseModel):
    version: Literal[1] = 1
    # 音轨的位置，相对视频目录
    track: str
    rate: int
    samples: int
    # 原音轨的采样率和声道数，只作记录
    source_rate: int
    source_channels: int
    # 原音轨比画面晚开始多少毫秒（负数是早开始）；导出时已经对齐，下游不用再管
    offset_ms: int
