"""跑一次：环境层搭好 → 适配器接登录、装 skill → 无头启动 → 收会话记录 → 拆登录 → 归档。"""

import json
import logging
import os
import shutil
import signal
import subprocess
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

from vidoc_bench.clients.base import Client
from vidoc_bench.env import files, toolbox, warm
from vidoc_bench.env.arm import CALLS, Arm
from vidoc_bench.env.layout import RunDir, create
from vidoc_bench.record import STDOUT, TIMES
from vidoc_bench.task import Task

log = logging.getLogger(__name__)

SUMMARY = "summary.json"
TRAJECTORY = "trajectory.json"
_KILL_GRACE = 10
# macOS 自带的 Python（/usr/bin/python3）往 HOME 里写的字节码缓存，和 agent 干活无关
ADDED = "files-added.json"
SYSTEM_CACHES = ("home/Library/Caches/com.apple.python/",)


def run_once(
    client: Client, arm: Arm, task: Task, runs_root: Path, results_root: Path, timeout: int
) -> Path:
    client.preflight()
    run = create(runs_root)
    log.info("运行 %s：%s / %s / %s", run.root.name, client.name, arm.name, task.name)
    shutil.copy2(task.video, run.work / task.filename)
    env = {
        "HOME": str(run.home),
        "TMPDIR": str(run.tmp) + "/",
        "PATH": toolbox.stock(run.bin),
        "LANG": os.environ.get("LANG", "en_US.UTF-8"),
        "USER": os.environ.get("USER", ""),
        "LOGNAME": os.environ.get("LOGNAME", ""),
        "SHELL": os.environ.get("SHELL", "/bin/zsh"),
        "TERM": "dumb",
    }
    env |= arm.setup(run)
    client.prepare(run, arm)
    launch = client.launch(run, arm, task.prompt())
    env |= launch.env
    toolbox.pin(run.home, env["PATH"])
    laid = warm.lay(client.name, client.warm, run)

    areas = {"work": run.work, "home": run.home, "tmp": run.tmp, "vidoc-home": run.vidoc_home}
    before = {k: files.listing(p) for k, p in areas.items()}
    tmp_before = files.shared_tmp()
    started = datetime.now(UTC)
    try:
        exit_code, timed_out, wall = _execute(launch.argv, run, env, timeout)
    finally:
        client.cleanup(run)
    added = {k: files.added(before[k], files.listing(p)) for k, p in areas.items()}
    new_in_tmp = files.claim_shared_tmp(tmp_before, run.raw)
    warm.collect(client.name, client.warm, run)

    summary = {
        "id": run.root.name,
        "client": client.name,
        "arm": arm.name,
        "task": task.name,
        "prompt": task.prompt(),
        "argv": launch.argv,
        "started": started.isoformat(timespec="seconds"),
        "wall_seconds": round(wall, 1),
        "exit_code": exit_code,
        "timed_out": timed_out,
        "shared_tmp": new_in_tmp,
        "client_warm": laid,
        "vidoc_calls": _vidoc_calls(run),
    }
    (run.raw / ADDED).write_text(json.dumps(added, ensure_ascii=False, indent=1))
    dest = _archive(run, results_root)
    summarize(client, arm, RunDir(dest), summary)
    return dest


def summarize(client: Client, arm: Arm, run: RunDir, summary: dict[str, object]) -> None:
    """读会话记录、写统一格式和汇总。归档后也能单独重跑（读法改了时用）。"""
    traj = client.parse(run, arm)
    steps = traj.steps
    added = json.loads((run.raw / ADDED).read_text(encoding="utf-8"))
    summary |= {
        "files_added": {k: _size_summary(v) for k, v in _split_state(added, client).items()},
        "model": traj.model,
        "usage": traj.to_json()["usage"],
        "tool_calls": sum(1 for s in steps if s.kind == "tool"),
        "tool_errors": sum(1 for s in steps if s.kind == "tool" and s.error),
        "images_viewed": sum(len(s.images) for s in steps),
        "media_read": sum(len(s.media) for s in steps),
        "loaded": traj.loaded,
        "problems": traj.problems,
        "answer": traj.answer,
    }
    (run.raw / TRAJECTORY).write_text(json.dumps(traj.to_json(), ensure_ascii=False, indent=1))
    (run.raw / SUMMARY).write_text(json.dumps(summary, ensure_ascii=False, indent=1))


def _execute(
    argv: list[str], run: RunDir, env: dict[str, str], timeout: int
) -> tuple[int | None, bool, float]:
    """启动客户端，逐行收实时输出并记下每行到达的时间（有的客户端的事件不带时间）。"""
    start = time.monotonic()
    with (
        open(run.raw / STDOUT, "w", encoding="utf-8") as out,
        open(run.raw / TIMES, "w") as times,
        open(run.raw / "stderr.txt", "w", encoding="utf-8") as err,
    ):
        proc = subprocess.Popen(
            argv,
            cwd=run.work,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=err,
            text=True,
            encoding="utf-8",
            errors="replace",
            start_new_session=True,  # 超时时连同它起的子进程一起结束
        )
        assert proc.stdout is not None

        def pump() -> None:
            assert proc.stdout is not None
            for line in proc.stdout:
                out.write(line)
                times.write(f"{time.monotonic() - start:.3f}\n")

        reader = threading.Thread(target=pump, daemon=True)
        reader.start()
        timed_out = False
        try:
            proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            log.warning("超过 %d 秒，结束 %s", timeout, run.root.name)
            os.killpg(proc.pid, signal.SIGTERM)
            try:
                proc.wait(timeout=_KILL_GRACE)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait()
        reader.join(timeout=_KILL_GRACE)
    return proc.returncode, timed_out, time.monotonic() - start


def _vidoc_calls(run: RunDir) -> list[dict[str, object]]:
    path = run.raw / CALLS
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def _split_state(added: dict[str, dict[str, int]], client: Client) -> dict[str, dict[str, int]]:
    """各区域的新增里，把客户端自己的东西和系统缓存单拎出来，剩下的才是 agent 干活留下的。

    客户端自己的又分两类：底座路径下的（client-warm，底座齐了应该接近 0，不为 0 说明这次运行
    还在下载）和每次运行自己的状态（client-state：会话记录、状态库）。路径写成"区域/前缀"。
    """
    warm = tuple(f"{w}/" for w in client.warm) + client.warm
    state = tuple(f"{s}/" for s in client.state)
    split: dict[str, dict[str, int]] = {"client-warm": {}, "client-state": {}, "system-cache": {}}
    for area, found in added.items():
        split[area] = {}
        for rel, size in found.items():
            key = f"{area}/{rel}"
            if key.startswith(warm):
                split["client-warm"][key] = size
            elif key.startswith(state):
                split["client-state"][key] = size
            elif key.startswith(SYSTEM_CACHES):
                split["system-cache"][key] = size
            else:
                split[area][rel] = size
    return split


def _size_summary(found: dict[str, int]) -> dict[str, object]:
    return {"files": len(found), "megabytes": round(sum(found.values()) / 1e6, 2)}


def _archive(run: RunDir, results_root: Path) -> Path:
    results_root.mkdir(mode=0o700, parents=True, exist_ok=True)
    dest = results_root / run.root.name
    shutil.move(run.root, dest)
    return dest
