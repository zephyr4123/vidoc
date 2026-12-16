"""声音的输出：对齐画面的音轨 `audio/track.wav`，和记录它的 `.state/sound.json`。

音轨是单声道、16 位、22050 Hz，第 0 个采样就是画面的 0:00，长度等于片长。图表、转写、
agent 自己的分析都读这一份，不各解一遍、各用一种采样率；时间天然和画面对上。
"""

from typing import Literal

from pydantic import BaseModel

FILE = ".state/sound.json"
# 声音的产物都在这个目录：音轨是这一步的，图表由 watch/audio 画在旁边
DIR = "audio"
TRACK = f"{DIR}/track.wav"
RATE = 22_050


class Sound(BaseModel):
    version: Literal[1] = 1
    # 音轨的位置，相对视频目录
    track: str
    rate: int
    samples: int
