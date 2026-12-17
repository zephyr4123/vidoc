"""vidoc 的家：全局唯一的 ~/.vidoc/，程序、依赖、模型、密钥、产物都在这一个地方。

    ~/.vidoc/
    |-- bin/vidoc               全局命令，PATH 里只加这一个目录
    |-- env/                    程序本身：私有 uv、独立的 Python、vidoc 和依赖、下载和字体缓存
    |-- source                  从哪装的
    |-- skill/                  agent 的读法 SKILL.md、声音的看法 audio.md、转写的读法
    |                           speech.md、学手法再做一支的套餐 remake.md，随版本更新；
    |                           各客户端 skill 目录里的软链指向这里
    |-- skill-links             vidoc skill 建过的软链，卸载时按它删
    |-- models/                 转写模型，第一次用 whisper 转写（vidoc speech）时才下载
    |-- config.toml             设置：转写的默认引擎、默认语言；可以没有（见 config）
    |-- keys/                   云端转写引擎的密钥（doubao.env），只给本人读（600）；
    |                           vidoc rm、clean 只清 videos/，碰不到它和设置，卸载时一并删掉
    `-- videos/
        `-- <文件名>-<指纹前 8 位>/   一个视频的地图、主线图、补充图、声音，程序自用的在 .state/

只有一个地方：查、删、卸载都不用到处找，删掉这个目录就干干净净。
VIDOC_HOME 能把它挪走，只给测试隔离用。
"""

import hashlib
import os
import shutil
from pathlib import Path

VIDEOS = "videos"
SKILL = "skill"
MODELS = "models"
CONFIG = "config.toml"
KEYS = "keys"
# 目录名里带的指纹位数：撞上的概率可以忽略；万一撞上，增量戳里有完整指纹，
# 所有步骤会重跑，不会把两个视频的产物混在一起
SHORT = 8
_NAME_MAX = 40
_CHUNK = 1 << 20


def home() -> Path:
    override = os.environ.get("VIDOC_HOME")
    return Path(override) if override else Path.home() / ".vidoc"


def guide(root: Path) -> Path:
    """agent 的读法：每个视频的地图只写事实，读法都在这一份里。"""
    return root / SKILL / "SKILL.md"


def models(root: Path) -> Path:
    """转写模型放在这里，不放进第三方库各自默认的下载目录：删掉 ~/.vidoc/ 就干干净净。"""
    return root / MODELS


def config(root: Path) -> Path:
    """设置文件：默认值和开关。只由 config 读。"""
    return root / CONFIG


def keys(root: Path) -> Path:
    """云端引擎的密钥放在这里，每个引擎一个文件，只给本人读（600）。只由 config 读。"""
    return root / KEYS


def chart_cache(root: Path) -> Path:
    """matplotlib 的字体缓存：默认写进 ~/.matplotlib/，这里改到环境目录里，随环境一起删。"""
    return root / "env" / "matplotlib"


def fingerprint(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def dir_name(stem: str, video_fingerprint: str) -> str:
    """文件名里的字和数字留下，其余换成 -，人和 AI 一看就知道是哪个视频。"""
    words = "".join(c if c.isalnum() else " " for c in stem).split()
    readable = "-".join(words)[:_NAME_MAX].strip("-") or "video"
    return f"{readable}-{video_fingerprint[:SHORT]}"


def video_dir(videos: Path, stem: str, video_fingerprint: str) -> Path:
    """同一内容只占一个目录：先按指纹找已有的（文件改了名也认得），没有再按名字新建。"""
    short = video_fingerprint[:SHORT]
    existing = sorted(d for d in videos.glob(f"*-{short}") if d.is_dir())
    return existing[0] if existing else videos / dir_name(stem, video_fingerprint)


def video_dirs(root: Path) -> list[Path]:
    videos = root / VIDEOS
    if not videos.is_dir():
        return []
    return sorted(d for d in videos.iterdir() if d.is_dir())


def size(path: Path) -> int:
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())


def remove(video: Path) -> None:
    shutil.rmtree(video)
