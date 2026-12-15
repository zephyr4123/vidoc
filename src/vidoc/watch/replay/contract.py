"""还原的输出：`replay/` 下的对比视频、最差时刻截图和 `report.json`。

对比视频三栏并排：原视频 | 保留帧原图（只看时间上丢了什么）| AI 实际看到的格子（时间加清晰度）。
只用来验证切分，不在给 AI 看的流程里。
"""

from typing import Literal

from pydantic import BaseModel

DIR = "replay"
FILE = "replay/report.json"
VIDEO = "compare.mp4"


class Stat(BaseModel):
    mean: float
    p5: float
    min: float


class Moment(BaseModel):
    ms: int
    frame: int
    shown: str
    ssim_kept: float
    ssim_ai: float
    image: str


class Report(BaseModel):
    version: Literal[1] = 1
    video: str
    frame_count: int
    main_frames: int
    break_frames: int
    sheets: int
    # 所有拼图按 Claude 的图片计费公式估算的 token；评测用，其他模型另算
    tokens: int
    # 和原视频逐帧比的结构相似度（SSIM，1 为完全一样）
    ssim_kept: Stat
    ssim_ai: Stat
    # 对照：只看主线图、不看补充图时 AI 看到的
    ssim_ai_main_only: Stat
    worst: list[Moment]
    elapsed_s: float
