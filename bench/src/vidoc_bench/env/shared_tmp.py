"""/tmp 顶层：agent 可能写死 /tmp/<名字>，不走这次运行的 TMPDIR。

跑完认领：这次新出现、且这次的会话输出里出现过 /tmp/<名字> 的，算 agent 这次留下的，收进归档
（本机不留东西，同一条线的下一次运行也看不到它）。客户端自己的（如 Claude 的 cc-socks）不动；
没出现在输出里的可能是本机别的程序建的，只列出来不动。

几条线同时跑时，同一个名字可能被两次运行同时用着（互相看到对方的文件）：
- 还在跑的运行（运行根目录下还没写 run.json 的）的输出里也出现这个名字：复制一份，不搬走；
- 两次运行时间上重叠、用了同一个名字的，记进 contested，汇总里报成问题。
  先跑完的那次记在台账里（运行根目录下的 ledger），后跑完的对着台账查。
"""

import json
import re
import shutil
import time
from pathlib import Path

from vidoc_bench.env import files
from vidoc_bench.env.layout import RunDir

SHARED_TMP = Path("/private/tmp")
LEDGER = "shared-tmp-ledger.jsonl"


def listing() -> set[str]:
    try:
        return {p.name for p in SHARED_TMP.iterdir()}
    except PermissionError as e:
        raise RuntimeError(f"读不了 {SHARED_TMP}：{e}") from e


def claim(before: set[str], run: RunDir, own: tuple[str, ...], started: float) -> dict[str, object]:
    text = run.stdout.read_text(encoding="utf-8", errors="replace")
    mentioned = {n for n in re.findall(r"/tmp/([\w.-]+)", text) if n not in own}
    now_present = listing()
    active = _active_outputs(run)
    ledger = run.root.parent / LEDGER
    past = _read_ledger(ledger)
    end = time.time()

    moved, copied, unclaimed = [], [], []
    contested: dict[str, list[str]] = {}
    for name in sorted(now_present - before):
        if name not in own and name not in mentioned:
            unclaimed.append(name)
    for name in sorted(mentioned):
        pattern = re.compile(rf"/tmp/{re.escape(name)}(?![\w.-])")
        if not pattern.search(text):
            continue  # 只是更长名字的前缀
        users = sorted(rid for rid, out in active.items() if pattern.search(out))
        overlap = sorted(
            str(e["run"])
            for e in past
            if e["name"] == name
            and e["run"] != run.root.name
            and float(e["start"]) < end
            and float(e["end"]) > started
        )
        exists = name in now_present
        if (exists and users) or overlap:
            contested[name] = sorted(set((users if exists else []) + overlap))
        if name not in now_present - before:
            continue  # 不在了，或是这次开始前就有的：不归这次
        run.shared_tmp.mkdir(exist_ok=True)
        if users:
            files.clone(SHARED_TMP / name, run.shared_tmp / name)
            copied.append(name)
        else:
            shutil.move(SHARED_TMP / name, run.shared_tmp / name)
            moved.append(name)
        with open(ledger, "a", encoding="utf-8") as f:
            f.write(
                json.dumps({"name": name, "run": run.root.name, "start": started, "end": end})
                + "\n"
            )
    return {
        "moved_into_run": moved,
        "copied_into_run": copied,
        "contested": contested,
        "unclaimed": unclaimed,
    }


def _active_outputs(run: RunDir) -> dict[str, str]:
    """同一运行根目录下别的、还在跑的运行的实时输出。"""
    out = {}
    for other in run.root.parent.iterdir():
        if other == run.root or not other.is_dir():
            continue
        sibling = RunDir(other)
        if sibling.stdout.exists() and not sibling.facts.exists():
            out[other.name] = sibling.stdout.read_text(encoding="utf-8", errors="replace")
    return out


def _read_ledger(path: Path) -> list[dict[str, str | float]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
