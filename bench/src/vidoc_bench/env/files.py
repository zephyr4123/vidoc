"""运行前后的文件对比：量"干净程度"，即 agent 在哪里留下了什么。

这次运行的 work、home、tmp 整个对比；另外看 /tmp 顶层，agent 可能写死 /tmp。/tmp 是全机共用的，
同时跑的别的运行也会在那里新建东西，归属按会话输出里出现的路径判断。
"""

import shutil
from pathlib import Path

from vidoc_bench.record import STDOUT

SHARED_TMP = Path("/private/tmp")


def listing(root: Path) -> dict[str, int]:
    """相对路径 → 字节数。不跟软链：登录桥、模型软链指向的本机文件不算这次运行的。"""
    if not root.exists():
        return {}
    out: dict[str, int] = {}
    for p in root.rglob("*"):
        if p.is_symlink() or not p.is_file():
            continue
        out[str(p.relative_to(root))] = p.stat().st_size
    return out


def added(before: dict[str, int], after: dict[str, int]) -> dict[str, int]:
    """新增和变大变小了的文件。"""
    return {k: v for k, v in after.items() if before.get(k) != v}


def claim_shared_tmp(before: set[str], raw: Path) -> dict[str, list[str]]:
    """/tmp 顶层新出现的：这次的会话输出里出现过 /tmp/<名字> 的，算这次留下的，搬进归档的
    shared-tmp/（本机不留东西）；其余可能是同时跑的别的东西建的，只列出来不动。"""
    text = (raw / STDOUT).read_text(encoding="utf-8", errors="replace")
    mine, others = [], []
    for name in sorted(shared_tmp() - before):
        if f"/tmp/{name}" in text:
            dest = raw / "shared-tmp"
            dest.mkdir(exist_ok=True)
            shutil.move(SHARED_TMP / name, dest / name)
            mine.append(name)
        else:
            others.append(name)
    return {"moved_into_run": mine, "unclaimed": others}


def shared_tmp() -> set[str]:
    try:
        return {p.name for p in SHARED_TMP.iterdir()}
    except PermissionError as e:
        raise RuntimeError(f"读不了 {SHARED_TMP}：{e}") from e
