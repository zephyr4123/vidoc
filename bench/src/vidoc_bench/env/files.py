"""运行前后的文件对比：量"干净程度"，即 agent 在哪里留下了什么。

这次运行的 work、home、tmp、vidoc-home 整个对比；另外看 /tmp 顶层，agent 可能写死 /tmp。
"""

import re
import shutil
import subprocess
from pathlib import Path

from vidoc_bench.env.layout import RunDir

SHARED_TMP = Path("/private/tmp")
# macOS 自带的 Python（/usr/bin/python3）往 HOME 里写的字节码缓存，和 agent 干活无关
SYSTEM_CACHES = ("home/Library/Caches/com.apple.python/",)


def clone(src: Path, dst: Path) -> None:
    """APFS 克隆：瞬间完成、不占额外空间，改了也不影响原件。"""
    dst.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    subprocess.run(["/bin/cp", "-cR", str(src), str(dst)], check=True)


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


def classify(
    added: dict[str, dict[str, int]], state: tuple[str, ...], warm: tuple[str, ...]
) -> dict[str, dict[str, object]]:
    """各区域的新增里，把客户端自己的东西和系统缓存单拎出来，剩下的才是 agent 干活留下的。

    客户端自己的分两类：底座路径下的（client-warm，底座齐了应该是 0，不为 0 说明这次运行还在
    下载）和每次运行自己的状态（client-state：会话记录、状态库）。路径都写成"区域/前缀"。
    返回每类的文件数和体积。
    """
    warm_prefixes = tuple(f"{w}/" for w in warm) + warm
    state_prefixes = tuple(f"{s}/" for s in state)
    split: dict[str, dict[str, int]] = {"client-warm": {}, "client-state": {}, "system-cache": {}}
    for area, found in added.items():
        split[area] = {}
        for rel, size in found.items():
            key = f"{area}/{rel}"
            if key.startswith(warm_prefixes):
                split["client-warm"][key] = size
            elif key.startswith(state_prefixes):
                split["client-state"][key] = size
            elif key.startswith(SYSTEM_CACHES):
                split["system-cache"][key] = size
            else:
                split[area][rel] = size
    return {
        k: {"files": len(v), "megabytes": round(sum(v.values()) / 1e6, 2)} for k, v in split.items()
    }


def claim_shared_tmp(before: set[str], run: RunDir, own: tuple[str, ...]) -> dict[str, list[str]]:
    """/tmp 顶层新出现的：这次的会话输出里出现过 /tmp/<名字> 的，算 agent 这次留下的，搬进归档
    （本机不留东西，下一次运行也看不到它）；客户端自己的（own，如 Claude 的 cc-socks）不动；
    其余可能是本机别的程序建的，只列出来不动。

    现在一次只跑一个；并行跑之前要改：同名目录可能正被另一次运行用着，不能当场搬走。
    """
    text = run.stdout.read_text(encoding="utf-8", errors="replace")
    mine, others = [], []
    for name in sorted(shared_tmp() - before):
        if name in own:
            continue
        if re.search(rf"/tmp/{re.escape(name)}(?![\w.-])", text):
            run.shared_tmp.mkdir(exist_ok=True)
            shutil.move(SHARED_TMP / name, run.shared_tmp / name)
            mine.append(name)
        else:
            others.append(name)
    return {"moved_into_run": mine, "unclaimed": others}


def shared_tmp() -> set[str]:
    try:
        return {p.name for p in SHARED_TMP.iterdir()}
    except PermissionError as e:
        raise RuntimeError(f"读不了 {SHARED_TMP}：{e}") from e
