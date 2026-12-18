"""给 agent 的环境变量和 PATH 里的工具：两组一样，和一台普通开发机差不多。

只从固定的几个目录找，不用评测框架自己的 PATH（那里第一个是框架的 .venv）。
不给 brew：agent 想装东西只能装进这次运行的 HOME（pip --user、各种缓存），不碰本机。

有的客户端用登录 shell 跑命令（Codex 是 zsh -lc）。macOS 的 /etc/zprofile、/etc/profile 会经
path_helper 把系统目录排到最前、再加回 /opt/homebrew/bin，工具箱就被挤到最后。所以在这次的 HOME 里
放登录 shell 最后读的几个文件，把 PATH 改回来，各家拿到的工具才一样。
"""

import logging
import os
import shlex
import shutil
from pathlib import Path

from vidoc_bench.env.layout import RunDir

log = logging.getLogger(__name__)

REQUIRED = ("ffmpeg", "ffprobe", "python3")
OPTIONAL = ("pip3", "node", "npm", "npx", "git", "rg", "curl", "jq")
SYSTEM = ("/usr/bin", "/bin", "/usr/sbin", "/sbin")
_SEARCH = os.pathsep.join(("/opt/homebrew/bin", "/usr/local/bin", *SYSTEM))


KEYCHAINS = Path("Library") / "Keychains"


def link_keychains(run: RunDir) -> None:
    """macOS 按 HOME 找用户的钥匙串。HOME 换成了这次运行的，就把用户的钥匙串目录软链进来：
    存在钥匙串里的登录读得到，客户端刷新后的令牌也存得回去（存不进时 macOS 会弹窗）。"""
    link = run.home / KEYCHAINS
    link.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    link.symlink_to(Path.home() / KEYCHAINS)


def unlink_keychains(run: RunDir) -> None:
    link = run.home / KEYCHAINS
    if link.is_symlink():
        link.unlink()


def find(name: str) -> str | None:
    return shutil.which(name, path=_SEARCH)


LOGIN_FILES = (".zprofile", ".bash_profile", ".profile")


def stock(bin_dir: Path) -> str:
    """在 bin_dir 里放好工具的软链，返回这次运行的 PATH。"""
    for name in (*REQUIRED, *OPTIONAL):
        found = find(name)
        if found is None:
            if name in REQUIRED:
                raise RuntimeError(f"本机找不到 {name}，环境层搭不起来")
            log.info("本机没有 %s，这次运行的 PATH 里也没有", name)
            continue
        (bin_dir / name).symlink_to(found)
    return os.pathsep.join((str(bin_dir), *SYSTEM))


def environ(run: RunDir) -> dict[str, str]:
    """最小的环境变量：不继承评测框架的环境（里面有框架的 .venv、本机的各种配置和密钥）。"""
    return {
        "HOME": str(run.home),
        "TMPDIR": str(run.tmp) + "/",
        "PATH": stock(run.bin),
        "LANG": os.environ.get("LANG", "en_US.UTF-8"),
        "USER": os.environ.get("USER", ""),
        "LOGNAME": os.environ.get("LOGNAME", ""),
        "SHELL": os.environ.get("SHELL", "/bin/zsh"),
        "TERM": "dumb",
    }


def pin(home: Path, path: str) -> None:
    """登录 shell 读完系统的配置后，把 PATH 改回这次运行的。"""
    for name in LOGIN_FILES:
        (home / name).write_text(f"export PATH={shlex.quote(path)}\n")
