"""作业目录：每个视频按内容指纹一个目录，默认放在用户缓存目录下。"""

import hashlib
from pathlib import Path

import platformdirs

_CHUNK = 1 << 20


def fingerprint(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def default_dir(video_fingerprint: str) -> Path:
    return platformdirs.user_cache_path("vidoc") / video_fingerprint[:16]
