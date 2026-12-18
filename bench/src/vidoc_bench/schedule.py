"""一轮：每家一条线，各线同时跑；线内按题目依次跑，同一道题的两组交替先后。

每条线是一个单独的进程（vidoc-bench lane），日志写在 <轮次>/lanes/<家>.log。按 Ctrl-C
时各线一起收到中断，正在跑的客户端连同子进程一起结束。只停一条线：给那条线的进程发
SIGTERM（kill <pid>），同样走收尾。
"""

import logging
import signal
import subprocess
import sys
from pathlib import Path

from vidoc_bench import runner
from vidoc_bench.clients.base import Client
from vidoc_bench.env.arm import Arm
from vidoc_bench.env.layout import RUNS_ROOT
from vidoc_bench.task import Task

log = logging.getLogger(__name__)


def round_(
    clients: list[str], tasks: list[str], arms: list[str], results_root: Path, timeout: int
) -> int:
    """起各条线，等全部结束。返回出错的线数。"""
    lanes = results_root / "lanes"
    lanes.mkdir(mode=0o700, parents=True, exist_ok=True)
    procs = {}
    for name in clients:
        argv = [sys.executable, "-m", "vidoc_bench.cli", "-v", "lane", "--client", name]
        argv += ["--tasks", *tasks, "--arms", *arms]
        argv += ["--results-root", str(results_root), "--timeout", str(timeout)]
        with open(lanes / f"{name}.log", "a", encoding="utf-8") as out:
            procs[name] = subprocess.Popen(argv, stdout=out, stderr=subprocess.STDOUT)
        log.warning("线 %s 已开始，日志 %s", name, lanes / f"{name}.log")
    failed = 0
    for name, proc in procs.items():
        code = proc.wait()
        log.warning("线 %s 结束，退出码 %d", name, code)
        failed += code != 0
    return failed


def lane(
    client: Client, tasks: list[Task], arms: list[Arm], results_root: Path, timeout: int
) -> int:
    """一条线：一家的全部运行依次跑。一次没跑完记下来接着跑下一次。返回没跑完的次数。"""
    _interruptible()
    failed = 0
    for i, task in enumerate(tasks):
        # 交替先后：同一家前后两次之间有服务端缓存、本机缓存的差别，不让某一组总是先跑
        for arm in arms if i % 2 == 0 else list(reversed(arms)):
            try:
                dest = runner.run_once(client, arm, task, RUNS_ROOT, results_root, timeout)
                log.warning("完成 %s", dest)
            except Exception:
                log.exception("没跑完：%s / %s / %s", client.name, arm.name, task.name)
                failed += 1
    return failed


def _interruptible() -> None:
    """SIGINT、SIGTERM 都抛 KeyboardInterrupt，走运行的收尾（停客户端、拆登录）。

    用 & 放到后台启动的进程，shell 会把 SIGINT 设成忽略；SIGTERM 默认直接结束进程、不走收尾，
    客户端会留在后台接着跑。
    """

    def stop(signum: int, frame: object) -> None:
        raise KeyboardInterrupt(signal.Signals(signum).name)

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
