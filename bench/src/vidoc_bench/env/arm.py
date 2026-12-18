"""组：装不装 vidoc。两组的差别只在这里，别的都由环境层统一给。

装 vidoc 的组：
- VIDOC_HOME 指到这次运行里，产物落在这里，不吃上一次的缓存；
- 一次性安装的东西预先放好，不算进每次运行的时间：转写模型软链到本机那份；声音图表用的
  matplotlib 字体缓存克隆一份（没有它，第一次 vidoc audio 要多花约 7 秒重建）；
- 不放 keys/，只能用本地 whisper；
- skill 拷一份进 VIDOC_HOME，各家的适配器按自己的方式装（clients/）；
- PATH 里的 vidoc 是一层记账的包装：记下参数、起止和退出码，再交给全局的 vidoc。
  vidoc 自己花的时间从这里来，和客户端怎么记会话无关。包装放在固定位置、每次运行软链过去：
  macOS 第一次执行新写的可执行文件要多花约 0.6 秒（按文件算），每次新写一份就算进了这一组。
"""

import os
import shutil
from pathlib import Path
from typing import Protocol

from vidoc_bench.env import files, toolbox
from vidoc_bench.env.layout import TOOLS_ROOT, RunDir

VIDOC = Path.home() / ".vidoc"
# vidoc 把 MPLCONFIGDIR 设在 VIDOC_HOME 下的这里（vidoc 的 workspace.chart_cache）
CHART_CACHE = Path("env") / "matplotlib"

_SHIM = """#!{python}
# 记账的包装：记下这次 vidoc 调用的参数、起止和退出码，再交给真正的 vidoc。
# 记账文件在 VIDOC_HOME 旁边：{calls}
import json, os, subprocess, sys, time
start = time.time()
code = subprocess.call([{real!r}, *sys.argv[1:]])
with open(os.path.join(os.environ["VIDOC_HOME"], {calls!r}), "a", encoding="utf-8") as f:
    f.write(json.dumps({{"args": sys.argv[1:], "start": start,
                        "seconds": round(time.time() - start, 3), "exit": code}},
                       ensure_ascii=False) + "\\n")
sys.exit(code)
"""


class Arm(Protocol):
    name: str

    def setup(self, run: RunDir) -> dict[str, str]:
        """搭好这一组多出来的东西，返回要加的环境变量。"""
        ...

    def skill(self, run: RunDir) -> Path | None:
        """vidoc 的 skill 目录；不装 vidoc 的组没有。"""
        ...


class Plain:
    name = "plain"

    def setup(self, run: RunDir) -> dict[str, str]:
        return {}

    def skill(self, run: RunDir) -> Path | None:
        return None


class WithVidoc:
    name = "vidoc"

    def setup(self, run: RunDir) -> dict[str, str]:
        real = VIDOC / "bin" / "vidoc"
        if not real.exists():
            raise RuntimeError(f"本机没装 vidoc（{real} 不存在），先 sh install.sh")
        if not (VIDOC / CHART_CACHE).exists():
            raise RuntimeError(f"本机没有 {VIDOC / CHART_CACHE}，先在本机跑一次 vidoc audio")
        run.vidoc_home.mkdir(mode=0o700)
        (run.vidoc_home / "models").symlink_to(VIDOC / "models")
        files.clone(VIDOC / CHART_CACHE, run.vidoc_home / CHART_CACHE)
        shutil.copytree(VIDOC / "skill", run.vidoc_home / "skill")
        (run.bin / "vidoc").symlink_to(_shim(real, os.path.relpath(run.calls, run.vidoc_home)))
        return {"VIDOC_HOME": str(run.vidoc_home)}

    def skill(self, run: RunDir) -> Path | None:
        return run.vidoc_home / "skill"


def _shim(real: Path, calls: str) -> Path:
    """固定位置的记账包装；内容变了（换了 Python、vidoc 装到别处）才重写。"""
    content = _SHIM.format(python=toolbox.find("python3"), real=str(real), calls=calls)
    path = TOOLS_ROOT / "vidoc"
    if not path.exists() or path.read_text(encoding="utf-8") != content:
        TOOLS_ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
        tmp = path.with_name(".vidoc.tmp")
        tmp.write_text(content, encoding="utf-8")
        tmp.chmod(0o700)
        os.replace(tmp, path)
    return path


ARMS: dict[str, Arm] = {"plain": Plain(), "vidoc": WithVidoc()}
