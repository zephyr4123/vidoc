"""组：装不装 vidoc。两组的差别只在这里，别的都由环境层统一给。

装 vidoc 的组：
- VIDOC_HOME 指到这次运行里，产物落在这里，不吃上一次的缓存；
- 转写模型软链到本机那份（一次性安装，不算进每次运行的时间）；不放 keys/，只能用本地 whisper；
- skill 拷一份进 VIDOC_HOME，各家的适配器按自己的方式装（clients/）；
- PATH 里的 vidoc 是一层记账的包装：记下参数、起止和退出码，再交给全局的 vidoc。
  vidoc 自己花的时间从这里来，和客户端怎么记会话无关。
"""

import shutil
from pathlib import Path
from typing import Protocol

from vidoc_bench.env import toolbox
from vidoc_bench.env.layout import RunDir

VIDOC = Path.home() / ".vidoc"
CALLS = "vidoc-calls.jsonl"

_SHIM = """#!{python}
# 记账的包装：记下这次 vidoc 调用的参数、起止和退出码，再交给真正的 vidoc
import json, subprocess, sys, time
start = time.time()
code = subprocess.call([{real!r}, *sys.argv[1:]])
with open({log!r}, "a", encoding="utf-8") as f:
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
        run.vidoc_home.mkdir(mode=0o700)
        (run.vidoc_home / "models").symlink_to(VIDOC / "models")
        shutil.copytree(VIDOC / "skill", run.vidoc_home / "skill")
        python = toolbox.find("python3")
        shim = run.bin / "vidoc"
        shim.write_text(_SHIM.format(python=python, real=str(real), log=str(run.raw / CALLS)))
        shim.chmod(0o700)
        return {"VIDOC_HOME": str(run.vidoc_home)}

    def skill(self, run: RunDir) -> Path | None:
        return run.vidoc_home / "skill"


ARMS: dict[str, Arm] = {"plain": Plain(), "vidoc": WithVidoc()}
