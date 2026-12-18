"""开发 vidoc 本身的固定操作：门禁检查与发版，由 vidoc dev 调用。

CLI 是第一原则：会反复做的开发、调试、发版操作都收进 vidoc dev，以命令提供，不另写脚本，
人和 agent 用同一套命令。都在 vidoc 源码目录（当前目录或它的上级）里运行；门禁经 uv run
跑在源码目录自己的 .venv 里，与全局安装的 vidoc 无关。

发版的说明取 CHANGELOG.md 的「## 未发布」一节：平时随改随记，发版时把它定为「## X.Y.Z · 日期」。
推送之前任何一步不满足就停下，什么都不提交。
"""

import os
import re
import shutil
import subprocess
import tomllib
from datetime import date
from pathlib import Path

from vidoc import installer, workspace
from vidoc.split.speech.impl import whisper_cpp

# 合并、发版前必须全部通过；与 README「开发」一节一致
GATES: tuple[tuple[str, ...], ...] = (
    ("pytest",),
    ("ruff", "check", "."),
    ("ruff", "format", "--check", "."),
    ("mypy",),
    ("lint-imports",),
)
# 真模型转写测试读这个环境变量找模型，不设就跳过（见 tests/split/speech/test_whisper_real.py）
WHISPER_ENV = "VIDOC_TEST_WHISPER_MODEL"
UNRELEASED = "## 未发布"
# 发版提交改到的文件：版本号、锁文件、更新日志、两版 README 头部的版本徽章
RELEASED = ("pyproject.toml", "uv.lock", "CHANGELOG.md", "README.md", "README.en.md")
_VERSION = re.compile(r"\d+\.\d+\.\d+")
# shields.io 静态徽章：仓库私有时读不到 Release，版本号随发版改写
_BADGE = re.compile(r"-v\d+\.\d+\.\d+-blue")


class DevError(Exception):
    """开发命令停下：消息里写明原因和下一步。"""


def source_root(start: Path) -> Path:
    """start 所在的 vidoc 源码目录：它自己或最近的上级。"""
    here = start.resolve()
    for d in (here, *here.parents):
        if installer.is_source(d):
            return d
    raise DevError(f"{here} 不在 vidoc 源码目录里：到 git clone 下来的 vidoc 目录里运行")


def whisper_model(root: Path) -> Path:
    """真模型转写测试用的模型：就是 vidoc speech 下载到家目录里的那份。"""
    model = workspace.models(root) / whisper_cpp.MODEL_FILE
    if not model.is_file():
        raise DevError(
            f"还没有 whisper 模型（{model}）：先用 vidoc speech 转写任一视频，会自动下载约 488 MB"
        )
    if shutil.which("say") is None:
        raise DevError("真模型转写测试用 macOS 的 say 合成人声，本机没有 say")
    return model


def check(source: Path, model: Path | None = None) -> None:
    """跑全部门禁，第一个没过就停下。给了 model 时，测试里连真模型转写一起跑。"""
    env = dict(os.environ)
    if model:
        env[WHISPER_ENV] = str(model)
    uv = _tool("uv", "开发 vidoc 要用 uv：https://docs.astral.sh/uv/")
    for gate in GATES:
        _gate(uv, source, gate, env)


def release(source: Path, new: str) -> str:
    """发版 new（X.Y.Z）：核对，定更新日志，改版本号，跑门禁，再提交、打 tag、推送、
    建 GitHub Release。返回 tag。"""
    if not _VERSION.fullmatch(new):
        raise DevError(f"版本号写成 X.Y.Z，如 1.1.0；收到 {new}")
    tag = f"v{new}"
    _ready(source, tag)
    pyproject = source / "pyproject.toml"
    old = str(tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]["version"])
    if not _VERSION.fullmatch(old) or _parts(new) <= _parts(old):
        raise DevError(f"新版本 {new} 必须比当前 {old} 新")
    changelog = source / "CHANGELOG.md"
    stamped, notes = stamp_changelog(changelog.read_text(encoding="utf-8"), new, date.today())
    uv = _tool("uv", "开发 vidoc 要用 uv：https://docs.astral.sh/uv/")
    gh = _tool("gh", "发版要用 GitHub CLI 建 Release：装好后运行 gh auth login")

    print(f"{old} → {new}", flush=True)
    changelog.write_text(stamped, encoding="utf-8")
    text = pyproject.read_text(encoding="utf-8")
    pyproject.write_text(
        re.sub(rf'^version = "{re.escape(old)}"$', f'version = "{new}"', text, count=1, flags=re.M),
        encoding="utf-8",
    )
    for name in ("README.md", "README.en.md"):
        readme = source / name
        text = readme.read_text(encoding="utf-8")
        readme.write_text(_BADGE.sub(f"-v{new}-blue", text), encoding="utf-8")
    try:
        _gate(uv, source, ("lock", "-q"), dict(os.environ), run=False)
        for gate in GATES:
            _gate(uv, source, gate, dict(os.environ))
    except DevError as e:
        raise DevError(f"{e}；改动未提交，撤回：git checkout -- {' '.join(RELEASED)}") from e

    _git(source, "commit", "-q", "-m", f"发版 {new}", "--", *RELEASED)
    _git(source, "tag", "-a", tag, "-m", f"vidoc {new}")
    _git(source, "push", "-q", "origin", "main", tag)
    title = f"vidoc {new}"
    done = subprocess.run(
        [gh, "release", "create", tag, "--verify-tag", "--title", title, "--notes-file", "-"],
        cwd=source, input=notes, text=True, check=False,
    )  # fmt: skip
    if done.returncode != 0:
        raise DevError(
            f"{tag} 已推送，但 GitHub Release 没建成（gh 退出码 {done.returncode}）：修好后运行 "
            f"gh release create {tag} --verify-tag --title '{title}'，说明取 CHANGELOG.md 的这一节"
        )
    return tag


def stamp_changelog(text: str, new: str, day: date) -> tuple[str, str]:
    """把「## 未发布」一节定为「## new · 日期」：返回改后的全文和这一节的内容（Release 说明）。"""
    lines = text.splitlines(keepends=True)
    start = next((i for i, line in enumerate(lines) if line.rstrip() == UNRELEASED), None)
    if start is None:
        raise DevError(f"CHANGELOG.md 里没有「{UNRELEASED}」一节：在最上面写这一版改了什么")
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    notes = "".join(lines[start + 1 : end]).strip()
    if not notes:
        raise DevError(f"CHANGELOG.md 的「{UNRELEASED}」一节是空的：先写这一版改了什么")
    lines[start] = f"## {new} · {day.isoformat()}\n"
    return "".join(lines), f"{notes}\n"


def _ready(source: Path, tag: str) -> None:
    """发版前的核对：在 main 上、工作区干净、与 origin/main 一致、tag 还不存在。"""
    branch = _git(source, "branch", "--show-current")
    if branch != "main":
        raise DevError(f"只在 main 上发版，当前在 {branch or '游离的 HEAD'}")
    if _git(source, "status", "--porcelain"):
        raise DevError("工作区有未提交的改动：先提交或收起")
    _git(source, "fetch", "-q", "origin")
    if _git(source, "rev-parse", "HEAD") != _git(source, "rev-parse", "origin/main"):
        raise DevError("本地 main 与 origin/main 不一致：先同步")
    if _git(source, "tag", "--list", tag) or _git(
        source, "ls-remote", "--tags", "origin", f"refs/tags/{tag}"
    ):
        raise DevError(f"tag {tag} 已存在")


def _parts(version: str) -> tuple[int, ...]:
    return tuple(int(x) for x in version.split("."))


def _tool(name: str, hint: str) -> str:
    found = shutil.which(name)
    if found is None:
        raise DevError(f"找不到 {name}：{hint}")
    return found


def _gate(
    uv: str, source: Path, args: tuple[str, ...], env: dict[str, str], *, run: bool = True
) -> None:
    """uv run <门禁>（run=False 时是 uv 自己的子命令）；输出直接给人看，没过就停下。"""
    shown = ["uv", "run", *args] if run else ["uv", *args]
    print(f"→ {' '.join(shown)}", flush=True)
    done = subprocess.run([uv, *shown[1:]], cwd=source, env=env, check=False)
    if done.returncode != 0:
        raise DevError(f"没过：{' '.join(shown)}（退出码 {done.returncode}），原因见上面的输出")


def _git(source: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=source, capture_output=True, text=True, check=False)
    if done.returncode != 0:
        raise DevError(f"git {args[0]} 失败（退出码 {done.returncode}）：{done.stderr.strip()}")
    return done.stdout.strip()
