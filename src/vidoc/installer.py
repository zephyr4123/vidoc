"""vidoc 自己装自己：install、update、uninstall 的全部逻辑都在这里。

新机器上先由引子 install.sh 临时拿到 vidoc，再调 `vidoc install`；之后升级、卸载都是 vidoc 命令。
全部东西装进家目录（见 workspace）：

- 私有 uv：拷一份已有的 uv 进 env/，用户自己的 uv 升级、卸载都不影响 vidoc
- uv 的工具环境、Python、可执行文件、缓存都指到家目录里，只用 uv 管理的 Python
- 依赖版本按源码里的 uv.lock 钉死：uv tool install 自己不读锁文件
- shell 配置里加一段带标记的 PATH，卸载时按标记删掉
- skill（agent 的读法）从源码拷进家目录；装进哪个客户端由 agent 判断，
  vidoc 只按它给的目录建软链、记账，卸载时按记录删掉，不为任何一种 agent 写死位置
"""

import os
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

from vidoc import workspace

SOURCE_FILE = "source"
LINKS_FILE = "skill-links"
# 软链在客户端 skill 目录里的名字，也是 SKILL.md 开头写的 skill 名字
SKILL_NAME = "vidoc"
# 认 vidoc 源码目录：有这几个文件，且 pyproject.toml 里的包名是 vidoc
SOURCE_MARKERS = ("pyproject.toml", "uv.lock", f"{workspace.SKILL}/SKILL.md")
MARK_BEGIN = "# >>> vidoc >>>"
MARK_END = "# <<< vidoc <<<"
# 家目录里 vidoc 自己会建的东西，加上 Finder 打开过目录会留下的元数据；
# 卸载前核对，多出别的就不删，防止 VIDOC_HOME 指错地方时误删
OWNED = {
    "bin", "env", workspace.VIDEOS, workspace.SKILL, workspace.MODELS, workspace.CONFIG,
    workspace.KEYS,
    SOURCE_FILE, LINKS_FILE, ".DS_Store",
}  # fmt: skip


class InstallError(Exception):
    """装不上、升不了、卸不掉；消息里写明原因和下一步。"""


def install(root: Path, source: Path) -> Path:
    """从 source（vidoc 源码目录）装进 root，返回全局命令的路径。重复运行就是重装。"""
    source = source.resolve()
    if not is_source(source):
        raise InstallError(f"{source} 不是 vidoc 源码目录（要有 {'、'.join(SOURCE_MARKERS)}）")
    uv = _private_uv(root)
    constraints = root / "env" / "constraints.txt"
    _run_uv(
        uv, root, "export", "--project", str(source), "--frozen", "--no-dev",
        "--no-emit-project", "--no-hashes", "--format", "requirements.txt", "--quiet",
        "-o", str(constraints),
    )  # fmt: skip
    _run_uv(
        uv, root, "tool", "install", "--quiet", "--reinstall", "--managed-python",
        "--constraints", str(constraints), "--from", str(source), "vidoc",
    )  # fmt: skip
    # 从这次装的源码拷：升级时运行的是旧版代码，不能拷它自己带的那份
    skill = root / workspace.SKILL
    shutil.rmtree(skill, ignore_errors=True)
    shutil.copytree(source / workspace.SKILL, skill)
    (root / SOURCE_FILE).write_text(f"{source}\n", encoding="utf-8")
    return root / "bin" / "vidoc"


def is_source(path: Path) -> bool:
    """path 是不是 vidoc 源码目录。安装从这里装，vidoc dev 在这里跑。"""
    if not all((path / name).is_file() for name in SOURCE_MARKERS):
        return False
    try:
        project = tomllib.loads((path / "pyproject.toml").read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError):
        return False
    return bool(project.get("project", {}).get("name") == "vidoc")


def update(root: Path) -> Path:
    """从安装时记下的源码重装。"""
    record = root / SOURCE_FILE
    if not record.is_file():
        raise InstallError(f"vidoc 还没装到 {root}：在 vidoc 源码目录里运行 sh install.sh")
    return install(root, Path(record.read_text(encoding="utf-8").strip()))


def link_skill(root: Path, skills_dir: Path) -> tuple[Path, bool]:
    """在客户端的全局 skill 目录里建软链 vidoc，指向家目录里的 skill，并记下来。

    目录由 agent 给：它最清楚自己的客户端从哪读 skill。返回软链和这次是否新建。
    客户端目录本身不在（多半是猜错了）、或那里已有不是 vidoc 建的东西，都不动、报错。
    """
    target = root / workspace.SKILL
    if not workspace.guide(root).is_file():
        raise InstallError(f"{workspace.guide(root)} 不在：运行 vidoc update 重装")
    skills_dir = Path(os.path.abspath(skills_dir.expanduser()))
    if not skills_dir.parent.is_dir():
        raise InstallError(f"{skills_dir.parent} 不存在：确认这是你所在客户端的全局 skill 目录")
    link = skills_dir / SKILL_NAME
    if link.is_symlink() and _points_to(link, target):
        _record(root, link)
        return link, False
    if link.is_symlink() or link.exists():
        raise InstallError(f"{link} 已经存在，不是 vidoc 建的，没有动")
    skills_dir.mkdir(exist_ok=True)
    link.symlink_to(target.resolve(), target_is_directory=True)
    _record(root, link)
    return link, True


def skill_links(root: Path) -> list[Path]:
    """vidoc skill 建过的软链，按建的先后。"""
    record = root / LINKS_FILE
    if not record.is_file():
        return []
    return [Path(line) for line in record.read_text(encoding="utf-8").splitlines() if line]


def live_links(root: Path) -> list[Path]:
    """记录里还指向 vidoc skill 的软链：用户删了或换成自己的东西，就不算。"""
    target = root / workspace.SKILL
    return [p for p in skill_links(root) if p.is_symlink() and _points_to(p, target)]


def uninstall(root: Path) -> None:
    """删掉整个家目录，去掉各个 shell 配置里 vidoc 加的 PATH 和 vidoc skill 建的软链。"""
    root = root.resolve()
    user_home = Path.home().resolve()
    if root == Path("/") or root == user_home or root in user_home.parents:
        raise InstallError(f"拒绝删除 {root}")
    if root.exists():
        foreign = sorted(p.name for p in root.iterdir() if p.name not in OWNED)
        if foreign:
            raise InstallError(f"{root} 里有不是 vidoc 建的东西（{'、'.join(foreign)}），没有删")
    for rc in _all_shell_rcs():
        remove_path(rc)
    for link in live_links(root):
        link.unlink()
    if root.exists():
        shutil.rmtree(root)


def shell_rc() -> Path | None:
    """当前 shell 的配置文件；不认识的 shell 返回 None，由调用方提示用户手动加 PATH。"""
    match Path(os.environ.get("SHELL", "")).name:
        case "zsh":
            return Path(os.environ.get("ZDOTDIR") or Path.home()) / ".zshrc"
        case "bash":
            return Path.home() / (".bash_profile" if sys.platform == "darwin" else ".bashrc")
        case _:
            return None


def add_path(rc: Path, bin_dir: Path) -> bool:
    """在配置末尾放一段带标记的 PATH；已经一模一样就不动，返回是否改了文件。"""
    current = rc.read_text(encoding="utf-8") if rc.exists() else ""
    text = _without_block(current)
    if text and not text.endswith("\n"):
        text += "\n"
    wanted = f'{text}{MARK_BEGIN}\nexport PATH="{bin_dir}:$PATH"\n{MARK_END}\n'
    if wanted == current:
        return False
    _write_through(rc, wanted)
    return True


def remove_path(rc: Path) -> None:
    if not rc.is_file():
        return
    text = rc.read_text(encoding="utf-8")
    kept = _without_block(text)
    if kept != text:
        _write_through(rc, kept)


def _points_to(link: Path, target: Path) -> bool:
    return link.resolve() == target.resolve()


def _record(root: Path, link: Path) -> None:
    links = skill_links(root)
    if link not in links:
        text = "".join(f"{p}\n" for p in [*links, link])
        (root / LINKS_FILE).write_text(text, encoding="utf-8")


def _all_shell_rcs() -> list[Path]:
    home = Path.home()
    zsh = Path(os.environ.get("ZDOTDIR") or home) / ".zshrc"
    return [zsh, home / ".bashrc", home / ".bash_profile"]


def _without_block(text: str) -> str:
    kept: list[str] = []
    skipping = False
    for line in text.splitlines(keepends=True):
        bare = line.rstrip("\n")
        if bare == MARK_BEGIN:
            skipping = True
        elif bare == MARK_END:
            skipping = False
        elif not skipping:
            kept.append(line)
    return "".join(kept)


def _write_through(rc: Path, text: str) -> None:
    """写回原文件而不是换成新文件：配置文件是软链接（dotfiles）时不会被换成普通文件。"""
    with rc.open("w", encoding="utf-8") as f:
        f.write(text)


def _private_uv(root: Path) -> Path:
    uv = root / "env" / "uv"
    if _runs(uv):
        return uv
    # 引子把它用的 uv 通过 VIDOC_UV 传进来；手动运行时找 PATH 上的
    for candidate in (os.environ.get("VIDOC_UV"), shutil.which("uv")):
        if not candidate:
            continue
        uv.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(candidate, uv)
        if _runs(uv):
            return uv
    raise InstallError("找不到能用的 uv：请用安装命令（install.sh）安装，它会自动下载 uv")


def _runs(uv: Path) -> bool:
    if not uv.is_file():
        return False
    try:
        result = subprocess.run([str(uv), "--version"], capture_output=True, check=False)
    except OSError:
        return False
    return result.returncode == 0


def _run_uv(uv: Path, root: Path, *args: str) -> None:
    env = root / "env"
    variables = {
        "UV_TOOL_DIR": env / "tools",
        "UV_TOOL_BIN_DIR": root / "bin",
        "UV_PYTHON_INSTALL_DIR": env / "python",
        "UV_PYTHON_BIN_DIR": env / "python" / "bin",
        "UV_CACHE_DIR": env / "cache",
    }
    full_env = {**os.environ, **{k: str(v) for k, v in variables.items()}}
    result = subprocess.run([str(uv), *args], env=full_env, check=False)
    if result.returncode != 0:
        raise InstallError(f"uv {args[0]} 失败（退出码 {result.returncode}），原因见上面 uv 的输出")
