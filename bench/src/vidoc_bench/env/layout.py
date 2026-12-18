"""一次运行的目录。

跑的时候放在 RUNS_ROOT 下：往上一直到根目录都没有 CLAUDE.md、.agents/skills 这类会被客户端
当成项目读进去的东西（家目录下有，所以不放家目录）。目录名是随机编号，不带客户端、组的名字，
agent 从路径上看不出自己在哪一组。跑完整个目录搬进结果目录，RUNS_ROOT 里只剩正在跑的。
"""

import secrets
from dataclasses import dataclass
from pathlib import Path

RUNS_ROOT = Path("/Users/Shared/agent-runs")


@dataclass(frozen=True)
class RunDir:
    root: Path

    @property
    def work(self) -> Path:
        """工作目录：只放视频。"""
        return self.root / "work"

    @property
    def home(self) -> Path:
        """这次运行的 HOME：各家的配置和状态落在这里，本机的全局 skill、指令、记忆读不到。"""
        return self.root / "home"

    @property
    def tmp(self) -> Path:
        return self.root / "tmp"

    @property
    def bin(self) -> Path:
        """PATH 里唯一的工具目录（另加系统目录）。"""
        return self.root / "bin"

    @property
    def vidoc_home(self) -> Path:
        """只有装 vidoc 的组有。"""
        return self.root / "vidoc-home"

    @property
    def raw(self) -> Path:
        """原始输出、记账、统一格式的轨迹和汇总。"""
        return self.root / "raw"


def create(runs_root: Path) -> RunDir:
    runs_root.mkdir(mode=0o700, parents=True, exist_ok=True)
    run = RunDir(runs_root / secrets.token_hex(4))
    for d in (run.work, run.home, run.tmp, run.bin, run.raw):
        d.mkdir(mode=0o700, parents=True)
    return run
