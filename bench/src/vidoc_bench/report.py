"""一轮的报告：每道题一节，各家两组并排；数字、会话轨迹（工具调用的路径）、最终回答。

只读归档里的 summary.json、trajectory.json 和各线日志，写成 <轮次>/report.md。不打分。
"""

import json
from pathlib import Path

from vidoc_bench.env.layout import RunDir
from vidoc_bench.record import as_dict

CLIENT_ORDER = ("claude", "codex", "agy", "pi")  # a、b、c、d
ARM_LABEL = {"plain": "不装", "vidoc": "装 vidoc"}
OWN = ("client-warm", "client-state", "system-cache")  # 客户端自己的，不算 agent 留下的
INPUT_WIDTH = 110


def write(round_root: Path) -> Path:
    runs = sorted(
        (RunDir(p) for p in round_root.glob("*/*") if RunDir(p).summary.exists()),
        key=_order,
    )
    by_task: dict[str, list[RunDir]] = {}
    for run in runs:
        by_task.setdefault(run.root.parent.name, []).append(run)
    lines = [
        f"# 横评 {round_root.name}",
        "",
        f"共 {len(runs)} 次运行。不打分，数字和轨迹并排看。",
        "",
    ]
    lines += _lane_errors(round_root)
    for task, group in by_task.items():
        lines += _task_section(task, group)
    out = round_root / "report.md"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out


def _order(run: RunDir) -> tuple[str, int, str]:
    client, arm = run.root.name.split("-")[:2]
    rank = CLIENT_ORDER.index(client) if client in CLIENT_ORDER else len(CLIENT_ORDER)
    return run.root.parent.name, rank, arm


def _lane_errors(root: Path) -> list[str]:
    errors = [
        f"- {log.stem}：{line.split('没跑完：', 1)[1].strip()}"
        for log in sorted((root / "lanes").glob("*.log"))
        for line in log.read_text(encoding="utf-8", errors="replace").splitlines()
        if "没跑完：" in line
    ]
    return ["**没跑完的**（详见 lanes/ 下的日志）：", "", *errors, ""] if errors else []


def _task_section(task: str, runs: list[RunDir]) -> list[str]:
    summaries = [_load(r.summary) for r in runs]
    question = str(summaries[0]["prompt"]).split("\n\n视频文件")[0]
    lines = [f"## {task}", "", f"问题：{question}", ""]
    lines += [
        "| 家 | 组 | 答完（秒） | 工具 | 出错 | 看图 | 整段读 | vidoc（次/秒/失败） "
        "| 输入 | 缓存读 | 输出 | 推理 | 额度 | 留下的文件 | 问题 |",
        "|" + "---|" * 15,
    ]
    for s in summaries:
        lines.append(_row(s))
    lines += ["", "### 轨迹", ""]
    for run, s in zip(runs, summaries, strict=True):
        lines += [f"#### {_label(s)}", "", *_steps(_load(run.trajectory)), ""]
    lines += ["### 回答", ""]
    for s in summaries:
        answer = str(s["answer"]).strip() or "（没有回答）"
        lines += [f"#### {_label(s)}", ""] + [f"> {line}" for line in answer.splitlines()] + [""]
    return lines


def _row(s: dict[str, object]) -> str:
    usage = as_dict(s["usage"])
    calls = as_dict(s.get("vidoc_calls"))
    vidoc = f"{calls['count']}/{calls['seconds']}/{calls['failed']}" if calls else "—"
    answered = s["answer_seconds"]
    if s.get("timed_out"):
        answered = f"{answered}（超时）"
    cells = [
        str(s["client"]),
        ARM_LABEL.get(str(s["arm"]), str(s["arm"])),
        str(answered),
        str(s["tool_calls"]),
        str(s["tool_errors"]),
        str(s["images_viewed"]),
        str(s["media_read"]),
        vidoc,
        _k(usage.get("input")),
        _k(usage.get("cache_read")),
        _k(usage.get("output")),
        _k(usage.get("reasoning")),
        _quota(as_dict(s.get("quota"))),
        _left(as_dict(s.get("files_added"))),
        "；".join(str(p) for p in _list(s.get("problems"))) or "—",
    ]
    return "| " + " | ".join(c.replace("|", "\\|").replace("\n", " ") for c in cells) + " |"


def _steps(traj: dict[str, object]) -> list[str]:
    out = []
    for step in (as_dict(x) for x in _list(traj.get("steps"))):
        if step.get("kind") != "tool":
            continue
        text = " ".join(str(step.get("input", "")).split())
        if len(text) > INPUT_WIDTH:
            text = text[: INPUT_WIDTH - 1] + "…"
        marks = []
        if images := _list(step.get("images")):
            marks.append(f"图×{len(images)}")
        if media := _list(step.get("media")):
            marks.append(f"整段读×{len(media)}")
        if step.get("error"):
            marks.append("出错")
        t = step.get("t")
        at = f"{float(str(t)):.0f}s" if t is not None else "?"
        suffix = f"  [{'，'.join(marks)}]" if marks else ""
        out.append(f"1. `{at}` **{step.get('tool')}** {text}{suffix}")
    return out or ["（没有工具调用）"]


def _label(s: dict[str, object]) -> str:
    return f"{s['client']} · {ARM_LABEL.get(str(s['arm']), str(s['arm']))}"


def _quota(quota: dict[str, object]) -> str:
    names = {"five_hour": "5 小时", "seven_day": "7 天"}
    parts = []
    for window, span in quota.items():
        first, last = (float(str(v)) for v in _list(span))
        parts.append(f"{names.get(window, window)} {first:g}→{last:g}%")
    return "，".join(parts) or "—"


def _left(added: dict[str, object]) -> str:
    """agent 留下的（去掉客户端自己的和系统缓存），按区域列出。"""
    parts = []
    for area, info in added.items():
        info = as_dict(info)
        if area in OWN or not info.get("files"):
            continue
        parts.append(f"{area} {info['files']} 个 {info['megabytes']} MB")
    return "，".join(parts) or "—"


def _k(value: object) -> str:
    if value is None:
        return "—"
    n = int(str(value))
    return f"{n / 1000:.1f}k" if n >= 1000 else str(n)


def _load(path: Path) -> dict[str, object]:
    return as_dict(json.loads(path.read_text(encoding="utf-8")))


def _list(value: object) -> list[object]:
    return value if isinstance(value, list) else []
