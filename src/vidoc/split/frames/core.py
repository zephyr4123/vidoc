"""取帧的决策：每秒保留最后一帧（主帧）；一秒之内新增信息攒够预算就再留一帧（断点）。

只有一条规则：相邻两张保留帧之间，没被看到的新增信息量始终小于预算。
硬切、闪屏、滚动、动画都由同一个信息量来衡量，不分情况处理。信息量怎么测由 impl 决定。
"""

from dataclasses import dataclass, field

from vidoc.timeline.ids import break_id, second_id


@dataclass(frozen=True)
class FrameInfo:
    index: int
    ms: int
    # 这一帧带来的新增信息量（相对已经出现过的画面）
    info: int


@dataclass(frozen=True)
class Break:
    id: str
    frame: int
    ms: int
    # 从上一张保留帧到这一帧累积的信息量
    info: int


@dataclass
class SecondPlan:
    second: int
    frame: int
    ms: int
    info: int
    breaks: list[Break] = field(default_factory=list)

    @property
    def id(self) -> str:
        return second_id(self.second)


class Selector:
    """按时间顺序逐帧喂入；feed 返回这一刻新确定要保留的帧号，调用方据此立即存图。"""

    def __init__(self, budget: int) -> None:
        if budget <= 0:
            raise ValueError(f"信息预算必须为正：{budget}")
        self._budget = budget
        self._plans: list[SecondPlan] = []
        self._breaks: list[Break] = []  # 当前这一秒已确定的断点
        self._prev: FrameInfo | None = None
        self._acc = 0  # 上一张保留帧之后累积的信息量

    def feed(self, frame: FrameInfo) -> list[int]:
        if frame.ms < 0:
            raise ValueError(f"帧时间不能为负：{frame}")
        kept: list[int] = []
        prev = self._prev
        if prev is not None:
            if frame.ms < prev.ms:
                raise ValueError(f"帧时间倒退：{prev.ms} -> {frame.ms}")
            if frame.ms // 1000 > prev.ms // 1000:
                kept += self._close_seconds(prev, until=frame.ms // 1000)
        self._acc += frame.info
        if self._acc >= self._budget:
            second = frame.ms // 1000
            n = len(self._breaks) + 1
            self._breaks.append(Break(break_id(second, n), frame.index, frame.ms, self._acc))
            kept.append(frame.index)
            self._acc = 0
        self._prev = frame
        return kept

    def finish(self) -> list[SecondPlan]:
        if self._prev is not None:
            self._close_seconds(self._prev, until=self._prev.ms // 1000 + 1)
            self._prev = None
        return self._plans

    def _close_seconds(self, last: FrameInfo, until: int) -> list[int]:
        """last 是这一秒的最后一帧，成为主帧；到 until 之前没有新帧的秒，画面仍停在 last。"""
        info = self._acc
        if self._breaks and self._breaks[-1].frame == last.index:
            # 最后一帧刚好也触发了断点：它就是主帧，不重复算断点
            info = self._breaks.pop().info
        first = last.ms // 1000
        self._plans.append(SecondPlan(first, last.index, last.ms, info, self._breaks))
        for second in range(first + 1, until):
            self._plans.append(SecondPlan(second, last.index, last.ms, 0))
        self._breaks = []
        self._acc = 0
        return [last.index]
