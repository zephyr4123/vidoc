"""客户端底座：各家第一次启动时从网上下的纯缓存（如 Codex 的插件），环境层存一份，每次运行克隆进去。

每次运行都是全新的 HOME，客户端会当自己是第一次启动、重下一遍：既占空间，下载也和 agent 干活
同时进行、混进这次运行的耗时。哪些路径算底座由各家适配器声明（Client.warm，写成"区域/路径"，
如 home/.codex/plugins/cache），只放纯缓存；会话记录、状态库这些每次运行自己的东西不放。

放进去用 APFS 克隆（cp -c）：瞬间完成、不占额外空间，每次运行各拿一份，互不影响。
跑完把这次的版本挪回底座：客户端更新了缓存，下次就用新的；归档里也不再带这部分。
同一家一次只跑一个（一个订阅一条线），底座不会被两次运行同时改。
"""

import logging
import shutil
import subprocess
from pathlib import Path

from vidoc_bench.env.layout import RunDir

log = logging.getLogger(__name__)

STORE = Path(__file__).resolve().parents[3] / ".cache" / "clients"


def lay(client: str, paths: tuple[str, ...], run: RunDir) -> list[str]:
    """把底座克隆进这次运行，返回放进去了哪些；底座里还没有的，这次运行会自己下。"""
    laid = []
    for rel in paths:
        src = STORE / client / rel
        if not src.exists():
            log.info("%s 的底座里还没有 %s，这次运行自己下", client, rel)
            continue
        dst = run.root / rel
        dst.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        subprocess.run(["/bin/cp", "-cR", str(src), str(dst)], check=True)
        laid.append(rel)
    return laid


def collect(client: str, paths: tuple[str, ...], run: RunDir) -> None:
    """把这次运行的版本挪回底座，替换旧的。"""
    for rel in paths:
        src = run.root / rel
        if not src.exists() or src.is_symlink():
            continue
        dst = STORE / client / rel
        if dst.is_dir():
            shutil.rmtree(dst)
        elif dst.exists():
            dst.unlink()
        dst.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        shutil.move(src, dst)
