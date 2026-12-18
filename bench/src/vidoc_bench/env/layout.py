"""目录布局：评测目录、一次运行的目录和它 raw/ 下的文件，都只在这里定。

跑的时候放在 RUNS_ROOT 下：往上一直到根目录都没有 CLAUDE.md、.agents/skills 这类会被客户端
当成项目读进去的东西（家目录下有，所以不放家目录）。目录名是随机编号，不带客户端、组的名字，
agent 从路径上看不出自己在哪一组。跑完整个目录搬进结果目录，RUNS_ROOT 里只剩正在跑的；
没跑完就出错的留在原地，报错里说位置。
"""

import secrets
from dataclasses import dataclass
from pathlib import Path

BENCH = Path(__file__).resolve().parents[3]
RESULTS_ROOT = BENCH / "results"
CACHE = BENCH / ".cache"
RUNS_ROOT = Path("/Users/Shared/agent-runs")
# 客户端要从中性路径取的东西（路径会进 agent 看到的系统提示，评测目录的路径带 vidoc）
TOOLS_ROOT = Path("/Users/Shared/agent-tools")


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

    def areas(self) -> dict[str, Path]:
        """量干净程度的区域。区域名就是目录名：Client.state、warm 写的"区域/路径"按它拼。"""
        return {
            "work": self.work,
            "home": self.home,
            "tmp": self.tmp,
            "vidoc-home": self.vidoc_home,
        }

    def strays(self) -> list[Path]:
        """运行目录根上框架没建的东西：agent 从工作目录往上一级写的（如 ../analysis）。"""
        known = {p.name for p in self.areas().values()} | {self.bin.name, self.raw.name}
        return sorted(p for p in self.root.iterdir() if p.name not in known)

    @property
    def raw(self) -> Path:
        """原始输出、记账、统一格式的轨迹和汇总。"""
        return self.root / "raw"

    @property
    def facts(self) -> Path:
        """运行事实（起止、退出码、超时、命令行）：只有跑的当时拿得到，跑完先落盘，重读时不改。"""
        return self.raw / "run.json"

    @property
    def stdout(self) -> Path:
        return self.raw / "stdout.jsonl"

    @property
    def times(self) -> Path:
        """stdout 每行的到达时间（秒，距开跑），一行对一行。"""
        return self.raw / "stdout.times"

    @property
    def stderr(self) -> Path:
        return self.raw / "stderr.txt"

    @property
    def calls(self) -> Path:
        """装 vidoc 的组里每次 vidoc 调用的记账。"""
        return self.raw / "vidoc-calls.jsonl"

    @property
    def added(self) -> Path:
        """运行前后对比出的新增文件。"""
        return self.raw / "files-added.json"

    @property
    def shared_tmp(self) -> Path:
        """从 /tmp 认领回来的 agent 留下的东西。"""
        return self.raw / "shared-tmp"

    @property
    def trajectory(self) -> Path:
        return self.raw / "trajectory.json"

    @property
    def summary(self) -> Path:
        return self.raw / "summary.json"


def create(runs_root: Path) -> RunDir:
    runs_root.mkdir(mode=0o700, parents=True, exist_ok=True)
    run = RunDir(runs_root / secrets.token_hex(4))
    for d in (run.work, run.home, run.tmp, run.bin, run.raw):
        d.mkdir(mode=0o700, parents=True)
    return run
