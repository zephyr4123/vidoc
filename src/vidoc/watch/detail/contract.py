"""细节的输出：按需取的原画面都在视频目录的 `detail/` 下，文件名由取到的帧决定（见 step）；
每取一张交出一个 Taken，命令按它打印。"""

from dataclasses import dataclass
from pathlib import Path

from vidoc.watch.detail.core import Box

DIR = "detail"


@dataclass(frozen=True)
class Taken:
    """取出的一张图。"""

    file: Path
    # 对应命令里的第几个写法：单帧、一段时间各一个；--sheet 拼成的一张是这次全部的单帧
    specs: tuple[int, ...]
    # 图上每一格的时间（毫秒），按图上的顺序；原尺寸的单帧就一格
    shown: tuple[int, ...]
    # 一段时间里一共几帧（多于格数就是均匀取的）；其余的等于格数
    total: int
    # 只取了一块时，裁的是转正后原画面上的这一块
    box: Box | None
