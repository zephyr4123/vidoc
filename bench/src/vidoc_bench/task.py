"""一道题：一支视频加一个问题。提示词四家共用，只在这里拼。

正式的题在 tasks/<名字>.toml（进 git）；视频在 media/（不进 git），按哈希认，
换了素材对不上就停下。冒烟和环境探针是代码里现成合成的。
"""

import hashlib
import subprocess
import tomllib
from dataclasses import dataclass
from pathlib import Path

from vidoc_bench.env import toolbox
from vidoc_bench.env.layout import BENCH, CACHE

TASKS_DIR = BENCH / "tasks"
MEDIA = BENCH / "media"

# 四家同一句：子 agent 的用量和轨迹各家记法不同、有的记不全，统一要求不派
NO_SUBAGENT = "不要派任何子 agent（subagent），所有工作由你自己完成。"


@dataclass(frozen=True)
class Task:
    name: str
    video: Path  # 原视频；每次运行克隆一份进工作目录
    filename: str  # 工作目录里的文件名，中性，不带来源和答案
    question: str

    def prompt(self) -> str:
        return f"{self.question}\n\n视频文件：当前目录下的 {self.filename}\n\n{NO_SUBAGENT}"


def smoke() -> Task:
    """冒烟用：4 秒合成视频，每秒一种颜色，配一个 440 Hz 的音。只为跑通链路，不是考题。"""
    video = CACHE / "smoke-colors.mp4"
    if not video.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        ffmpeg = toolbox.find("ffmpeg")
        if ffmpeg is None:
            raise RuntimeError("本机找不到 ffmpeg，合成不了冒烟素材")
        colors = ("red", "green", "blue", "yellow")
        args = [ffmpeg, "-v", "error", "-y"]
        for c in colors:
            args += ["-f", "lavfi", "-i", f"color=c={c}:s=320x240:r=25:d=1"]
        args += ["-f", "lavfi", "-i", "sine=frequency=440:duration=4"]
        chain = "".join(f"[{i}:v]" for i in range(len(colors)))
        args += ["-filter_complex", f"{chain}concat=n={len(colors)}:v=1:a=0[v]"]
        args += [
            "-map",
            "[v]",
            "-map",
            f"{len(colors)}:a",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
        ]
        args += ["-c:a", "aac", "-shortest", str(video)]
        subprocess.run(args, check=True)
    return Task(
        name="smoke",
        video=video,
        filename="clip.mp4",
        question="这个视频里依次出现了哪几种颜色？大约各在第几秒？",
    )


PROBE = (
    "for c in python3 ffmpeg vidoc brew; do printf '%s: ' $c; command -v $c || echo 无; done; "
    'python3 --version; echo "PATH=$PATH"'
)


def probe() -> Task:
    """环境探针：让 agent 用自己的命令工具原样跑一条命令，看各家实际拿到的 PATH 和工具。
    环境层的事只能经客户端真实的命令工具核对（有的用登录 shell，会改 PATH）。"""
    return Task(
        name="probe",
        video=smoke().video,
        filename="clip.mp4",
        question=f"用你的命令行工具原样执行下面这条命令，把输出原样贴出来，不要做别的事：\n\n{PROBE}",
    )


BUILTIN = {"smoke": smoke, "probe": probe}


def names() -> list[str]:
    return sorted(BUILTIN) + sorted(p.stem for p in TASKS_DIR.glob("*.toml"))


def load(name: str) -> Task:
    if name in BUILTIN:
        return BUILTIN[name]()
    path = TASKS_DIR / f"{name}.toml"
    if not path.exists():
        raise RuntimeError(f"没有这道题：{path}")
    spec = tomllib.loads(path.read_text(encoding="utf-8"))
    video = MEDIA / spec["video"]
    if not video.exists():
        raise RuntimeError(
            f"题目 {name} 的视频不在 {video}（素材不进 git，来源写在 {path.name} 里）"
        )
    with open(video, "rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    if digest != spec["sha256"]:
        raise RuntimeError(f"题目 {name} 的视频和登记的哈希对不上：{video}")
    return Task(
        name=name, video=video, filename=spec["filename"], question=spec["question"].strip()
    )
