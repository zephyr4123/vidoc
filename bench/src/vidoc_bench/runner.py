"""跑一次：环境层搭好 → 适配器接登录、装 skill → 无头启动 → 收会话记录 → 拆登录 → 归档。

归档后读成统一格式（summarize），读法改了可以单独重跑。
"""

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
from vidoc_bench.env import files, shared_tmp, toolbox, warm
from vidoc_bench.env.arm import Arm
from vidoc_bench.env.layout import RunDir, create
from vidoc_bench.record import Trajectory, read_jsonl, stdout_events
from vidoc_bench.task import Task

log = logging.getLogger(__name__)

_KILL_GRACE = 10
# Client.state 里写成 shared-tmp/<名字> 的，是客户端自己在 /tmp 建的，不当成 agent 留下的
SHARED_TMP_AREA = "shared-tmp"
# 运行目录根上框架没建的：运行目录是新建的，里面的都算这次 agent 留下的
RUN_ROOT_AREA = "run-root"


def run_once(
    client: Client, arm: Arm, task: Task, runs_root: Path, results_root: Path, timeout: int
) -> Path:
    client.preflight()
    run = create(runs_root)
    log.info("运行 %s：%s / %s / %s", run.root.name, client.name, arm.name, task.name)
    facts: dict[str, object] = {
        "id": run.root.name,
        "client": client.name,
        "arm": arm.name,
        "task": task.name,
        "prompt": task.prompt(),
    }
    try:
        files.clone(task.video, run.work / task.filename)
        env = toolbox.environ(run) | arm.setup(run)
        try:
            client.prepare(run, arm)
            launch = client.launch(run, arm, task.prompt())
            env |= launch.env
            toolbox.pin(run.home, env["PATH"])
            facts["argv"] = launch.argv
            facts["client_warm"] = warm.lay(client.name, client.warm, run)
            before = {k: files.listing(p) for k, p in run.areas().items()}
            tmp_before = shared_tmp.listing()
            facts |= _execute(launch.argv, run, env, timeout)
        finally:
            client.cleanup(run)
        _write(run.facts, facts)
        _write(
            run.added, {k: files.added(before[k], files.listing(p)) for k, p in run.areas().items()}
        )
        facts["shared_tmp"] = shared_tmp.claim(
            tmp_before, run, _own_tmp(client), float(str(facts["started_epoch"]))
        )
        _write(run.facts, facts)
        warm.collect(client.name, client.warm, run)
    except BaseException:
        log.error("运行 %s 没跑完，目录留在 %s", run.root.name, run.root)
        raise
    dest = results_root / task.name / f"{client.name}-{arm.name}-{run.root.name}"
    dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    shutil.move(run.root, dest)
    summarize(client, arm, RunDir(dest))
    return dest


def summarize(client: Client, arm: Arm, run: RunDir) -> None:
    """读会话记录，写统一格式的轨迹和汇总。只读归档里的东西，读法改了随时可以重跑（reparse）。"""
    facts = json.loads(run.facts.read_text(encoding="utf-8"))
    traj = client.parse(run, arm)
    _relative_paths(traj, str(facts["id"]))
    traj.problems = list(dict.fromkeys(traj.problems + _checks(facts, traj, arm, run)))
    stamps = [t for t, _ in stdout_events(run.stdout, run.times) if t is not None]
    added = json.loads(run.added.read_text(encoding="utf-8"))
    added[SHARED_TMP_AREA] = files.listing(run.shared_tmp)
    added[RUN_ROOT_AREA] = {
        f"{p.name}/{rel}" if p.is_dir() else p.name: size
        for p in run.strays()
        for rel, size in (files.listing(p) if p.is_dir() else {"": p.stat().st_size}).items()
    }
    tools = [s for s in traj.steps if s.kind == "tool"]
    summary = facts | {
        # 第一条事件到达：客户端启动、登录完；最后一条：最终回答。墙钟另含启动和收尾
        "ready_seconds": stamps[0] if stamps else None,
        "answer_seconds": stamps[-1] if stamps else None,
        "model": traj.model,
        "usage": traj.to_json()["usage"],
        "quota": traj.quota,
        "tool_calls": len(tools),
        "tool_errors": sum(1 for s in tools if s.error),
        "images_viewed": sum(len(s.images) for s in traj.steps),
        "media_read": sum(len(s.media) for s in traj.steps),
        "vidoc_calls": _vidoc_calls(run, traj) if arm.skill(run) is not None else None,
        "files_added": files.classify(added, client.state, client.warm, client.scratch),
        "problems": traj.problems,
        "answer": traj.answer,
    }
    _write(run.trajectory, traj.to_json())
    _write(run.summary, summary)


def _checks(facts: dict[str, object], traj: Trajectory, arm: Arm, run: RunDir) -> list[str]:
    """和是哪一家无关的核对。"""
    problems = []
    if not traj.answer.strip():
        problems.append("没拿到最终回答")
    with_vidoc = arm.skill(run) is not None
    skills = traj.loaded.get("skills")
    if skills is not None:  # 这家报了 skill 清单才核对得了（agy 不报）
        if with_vidoc and "vidoc" not in skills:
            problems.append("装 vidoc 的组里没有 vidoc skill")
        if not with_vidoc and "vidoc" in skills:
            problems.append("不装 vidoc 的组里出现了 vidoc skill")
    claimed = facts.get("shared_tmp")
    contested = claimed.get("contested") if isinstance(claimed, dict) else None
    for name, others in (contested or {}).items():
        problems.append(f"和同时在跑的运行 {'、'.join(others)} 用了同一个 /tmp/{name}")
    _, bad = read_jsonl(run.stdout)
    if bad:
        problems.append(f"实时输出有 {bad} 行读不出，已跳过")
    text = run.stdout.read_text(encoding="utf-8", errors="replace")
    at = text.lower().find("vidoc")
    if not with_vidoc and "vidoc" not in str(facts["prompt"]).lower() and at >= 0:
        # 带上出现处的原文：看得出是读到了 vidoc 本身，还是只在进程列表、路径里瞥见
        excerpt = " ".join(text[max(0, at - 80) : at + 40].split())
        problems.append(f"不装 vidoc 的组的实时输出里出现了 vidoc：…{excerpt}…")
    return problems


def _vidoc_calls(run: RunDir, traj: Trajectory) -> dict[str, object]:
    """记账包装记下的 vidoc 调用（和客户端怎么记会话无关）。次数为 0 即装了没用上。"""
    rows, bad = read_jsonl(run.calls) if run.calls.exists() else ([], 0)
    if bad:
        traj.problems.append(f"vidoc 调用记账有 {bad} 行读不出")
    return {
        "count": len(rows),
        "seconds": round(sum(float(str(r.get("seconds", 0))) for r in rows), 1),
        "failed": sum(1 for r in rows if r.get("exit") != 0),
    }


def _relative_paths(traj: Trajectory, run_id: str) -> None:
    """看过的图、视频的路径：运行时的绝对路径（归档后已不在）改成"区域/相对路径"，跨运行对得上。"""
    marker = f"/{run_id}/"

    def rel(path: str) -> str:
        path = path.removeprefix("file://")
        return path.split(marker, 1)[1] if marker in path else path

    for step in traj.steps:
        step.images = [rel(p) for p in step.images]
        step.media = [rel(p) for p in step.media]


def _own_tmp(client: Client) -> tuple[str, ...]:
    prefix = f"{SHARED_TMP_AREA}/"
    return tuple(s.removeprefix(prefix) for s in client.state if s.startswith(prefix))


def _execute(argv: list[str], run: RunDir, env: dict[str, str], timeout: int) -> dict[str, object]:
    """启动客户端，逐行收实时输出并记下每行到达的时间（有的客户端的事件不带时间）。"""
    started = datetime.now(UTC)
    start = time.monotonic()
    with (
        open(run.stdout, "w", encoding="utf-8") as out,
        open(run.times, "w") as times,
        open(run.stderr, "w", encoding="utf-8") as err,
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
            start_new_session=True,  # 超时、中断时连同它起的子进程一起结束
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
            _stop(proc)
        except BaseException:
            _stop(proc)  # Ctrl-C 也不留下还在跑的客户端
            raise
        reader.join(timeout=_KILL_GRACE)
    return {
        "started": started.isoformat(timespec="milliseconds"),
        # 和 stdout.times 同一个原点：带绝对时间的会话记录（Codex）按它对齐
        "started_epoch": started.timestamp(),
        "wall_seconds": round(time.monotonic() - start, 1),
        "exit_code": proc.returncode,
        "timed_out": timed_out,
    }


def _stop(proc: subprocess.Popen[str]) -> None:
    os.killpg(proc.pid, signal.SIGTERM)
    try:
        proc.wait(timeout=_KILL_GRACE)
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        proc.wait()


def _write(path: Path, data: object) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1))
