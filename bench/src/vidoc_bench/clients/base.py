"""适配器的约定：每家一个，只管自己的怪癖。环境层（env/）给的东西适配器不重复做。"""

from dataclasses import dataclass
from typing import Protocol

from vidoc_bench.env.arm import Arm
from vidoc_bench.env.layout import RunDir
from vidoc_bench.record import Trajectory


@dataclass(frozen=True)
class Launch:
    argv: list[str]
    env: dict[str, str]  # 在环境层给的环境变量上再加的；密钥只走这里，不进命令行参数


class Client(Protocol):
    name: str
    # 客户端自己的状态（区域/前缀，如 home/.codex）：量干净程度时和 agent 留下的分开
    state: tuple[str, ...]
    # 状态里客户端划给 agent 写工作文件的地方（通配，如 agy 的 brain/*/scratch）：算 agent 留下的
    scratch: tuple[str, ...]
    # 其中能跨运行共用的纯缓存（第一次启动从网上下的），环境层存一份、每次克隆进去（env/warm.py）
    warm: tuple[str, ...]

    def preflight(self) -> None:
        """开跑前核对：登录还在、令牌够用。不行就抛错，说清要人做什么。"""
        ...

    def prepare(self, run: RunDir, arm: Arm) -> None:
        """接登录、装 skill、写这一家的配置。"""
        ...

    def launch(self, run: RunDir, arm: Arm, prompt: str) -> Launch:
        """无头启动：模型、推理档位、权限全部放行、输出会话事件。"""
        ...

    def cleanup(self, run: RunDir) -> None:
        """拆登录：令牌、凭据不跟着结果归档。"""
        ...

    def parse(self, run: RunDir, arm: Arm) -> Trajectory:
        """读会话记录，转成统一格式，并核对这次加载了什么。"""
        ...
