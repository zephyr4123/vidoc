"""转写的当前实现：whisper.cpp（经 pywhispercpp）加 small 模型，本机离线识别，自动识别语言。

- 声音用 PyAV 解成 whisper 要的 16 kHz 单声道浮点；时间按声音流和画面流的起点差校正，
  和画面在同一条时间线上。
- 模型只在真要转写时才下载，放进 ~/.vidoc/models/。不用 pywhispercpp 自带的下载：它默认存到
  系统的应用数据目录，直接写正式文件名（中断会留下半截文件被当成模型），也不查 HTTP 状态。
"""

import hashlib
import logging
import os
import urllib.request
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

import av
import numpy as np
from pywhispercpp.model import Model

from vidoc.split.speech.contract import SpeechUnavailable
from vidoc.split.speech.core import Line

log = logging.getLogger(__name__)

MODEL_FILE = "ggml-small.bin"
NAME = f"whisper.cpp {MODEL_FILE}"
# whisper.cpp 官方转换好的模型；大小和 SHA-256 取自 Hugging Face 上这个文件的记录，下载完逐一核对
MODEL_URL = f"https://huggingface.co/ggerganov/whisper.cpp/resolve/main/{MODEL_FILE}"
MODEL_SIZE = 487_601_967
MODEL_SHA256 = "1be3a9b2063867b937e64e2ec7483364a79917e157fa98c5d94b5c1fffea987b"
SAMPLE_RATE = 16_000
_CHUNK = 1 << 20


@dataclass(frozen=True)
class Heard:
    language: str | None
    lines: list[Line]


def transcribe(video: Path, video_index: int, models: Path) -> Heard:
    samples, offset_ms = decode_audio(video, video_index)
    if samples.size == 0:
        return Heard(None, [])
    language, lines = recognize(samples, ensure_model(models))
    shifted = [Line(x.start_ms + offset_ms, x.end_ms + offset_ms, x.text) for x in lines]
    return Heard(language, shifted)


def decode_audio(video: Path, video_index: int) -> tuple[np.ndarray, int]:
    """第一条音轨解成 16 kHz 单声道 float32，以及它比画面流晚开始多少毫秒。没有音轨给空数组。"""
    with av.open(str(video)) as container:
        if not container.streams.audio:
            return np.zeros(0, dtype=np.float32), 0
        audio = container.streams.audio[0]
        picture = container.streams[video_index]
        resampler = av.AudioResampler(format="flt", layout="mono", rate=SAMPLE_RATE)
        chunks: list[np.ndarray] = []
        first: float | None = None
        for frame in container.decode(audio):
            if first is None and frame.time is not None:
                first = frame.time
            chunks.extend(out.to_ndarray().reshape(-1) for out in resampler.resample(frame))
        chunks.extend(out.to_ndarray().reshape(-1) for out in resampler.resample(None))
        picture_start = float((picture.start_time or 0) * (picture.time_base or Fraction(0)))
    if not chunks:
        return np.zeros(0, dtype=np.float32), 0
    samples = np.concatenate(chunks).astype(np.float32, copy=False)
    start = picture_start if first is None else first
    return samples, round((start - picture_start) * 1000)


def ensure_model(models: Path) -> Path:
    """模型在 models 里就直接用，不在就下载。下载失败以 SpeechUnavailable 停下，说明原因。"""
    path = models / MODEL_FILE
    if path.is_file() and path.stat().st_size == MODEL_SIZE:
        return path
    models.mkdir(parents=True, exist_ok=True)
    log.warning(
        "第一次转写，先下载 Whisper 模型 %s（约 %d MB）到 %s",
        MODEL_FILE,
        MODEL_SIZE // 1_000_000,
        models,
    )
    try:
        download(MODEL_URL, path, MODEL_SIZE, MODEL_SHA256)
    except (OSError, ValueError) as e:
        raise SpeechUnavailable(
            f"下载转写模型失败：{e}（{MODEL_URL}）。网络通了重跑同一条命令即可，做好的画面不会重做"
        ) from e
    log.warning("模型已就绪：%s", path)
    return path


def download(url: str, dest: Path, size: int, sha256: str) -> None:
    """下到同目录的临时文件，大小和 SHA-256 都对才改成正式文件名；出任何错都不留下临时文件。"""
    tmp = dest.with_name(f"{dest.name}.{os.getpid()}.part")
    digest = hashlib.sha256()
    got = 0
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "vidoc"})
        with urllib.request.urlopen(request, timeout=60) as response, tmp.open("wb") as f:
            while chunk := response.read(_CHUNK):
                f.write(chunk)
                digest.update(chunk)
                got += len(chunk)
        if got != size or digest.hexdigest() != sha256:
            raise ValueError(
                f"下载到的文件不对：{got} 字节、SHA-256 {digest.hexdigest()}，"
                f"应为 {size} 字节、{sha256}"
            )
        os.replace(tmp, dest)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def recognize(samples: np.ndarray, model: Path) -> tuple[str | None, list[Line]]:
    """识别人声：先认语言（whisper 看开头 30 秒），再按这个语言转写。时间相对 samples 的开头。

    whisper.cpp 自己的日志和进度不打到终端，stdout 只留命令的输出。
    """
    whisper = Model(str(model), redirect_whispercpp_logs_to=None, print_progress=False)
    (language, _), _ = whisper.auto_detect_language(samples)
    segments = whisper.transcribe(samples, language=language)
    # whisper.cpp 的时间单位是 10 毫秒
    return language, [Line(s.t0 * 10, s.t1 * 10, s.text) for s in segments]
