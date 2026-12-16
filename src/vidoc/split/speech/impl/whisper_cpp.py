"""转写的当前实现：whisper.cpp（经 pywhispercpp）加 small 模型，本机离线识别，自动识别语言。

- 读声音这一步导出的音轨（第 0 个采样就是画面的 0:00），用 PyAV 换成 whisper 要的 16 kHz
  单声道浮点；识别出的时间就是画面时间，这里不再校正。
- 每 30 秒一个窗口，只听它自己，不把前面识别出的字当提示带进来：默认带着，一句错了就一路复读、
  时间跟着漂（长录音上的实测见架构文档第 5 节）。
  不开 whisper.cpp 自带的 VAD：它把人声段拼起来转写再把时间换算回去，静音前后的句子会被拉长、
  跨过整段静音，唱的歌词也当成不是人声全部丢掉（见架构文档 8.2 第 9 条）。
- 模型只在真要转写时才下载，放进 ~/.vidoc/models/。不用 pywhispercpp 自带的下载：它默认存到
  系统的应用数据目录，直接写正式文件名（中断会留下半截文件被当成模型），也不查 HTTP 状态。
"""

import hashlib
import http.client
import logging
import os
import urllib.request
from pathlib import Path

import av
import numpy as np

from vidoc.split.speech.contract import SpeechUnavailable
from vidoc.split.speech.core import Line
from vidoc.timeline.ids import Span

log = logging.getLogger(__name__)

MODEL_FILE = "ggml-small.bin"
NAME = f"whisper.cpp {MODEL_FILE}"
# whisper.cpp 官方转换好的模型；大小和 SHA-256 取自 Hugging Face 上这个文件的记录，下载完逐一核对
MODEL_URL = f"https://huggingface.co/ggerganov/whisper.cpp/resolve/main/{MODEL_FILE}"
MODEL_SIZE = 487_601_967
MODEL_SHA256 = "1be3a9b2063867b937e64e2ec7483364a79917e157fa98c5d94b5c1fffea987b"
SAMPLE_RATE = 16_000
_CHUNK = 1 << 20


def transcribe(
    track: Path, models: Path, window: Span | None = None
) -> tuple[str | None, list[Line]]:
    """识别出的语言和句子，时间是全片的。window：只听这一段、从它的起点开始（单独转写一段）；
    不给就听整条音轨。要听的是空的就什么都没有，不必准备模型。"""
    samples = load(track)
    offset = 0
    if window is not None:
        offset = window.start_ms
        samples = samples[offset * SAMPLE_RATE // 1000 : window.end_ms * SAMPLE_RATE // 1000]
    if samples.size == 0:
        return None, []
    language, lines = recognize(samples, ensure_model(models))
    return language, [Line(x.start_ms + offset, x.end_ms + offset, x.text) for x in lines]


def load(track: Path) -> np.ndarray:
    """对齐好的音轨换成 16 kHz 单声道 float32，第 0 个采样仍是画面的 0:00。"""
    resampler = av.AudioResampler(format="flt", layout="mono", rate=SAMPLE_RATE)
    chunks: list[np.ndarray] = []
    with av.open(str(track)) as container:
        for frame in container.decode(audio=0):
            chunks.extend(out.to_ndarray().reshape(-1) for out in resampler.resample(frame))
    chunks.extend(out.to_ndarray().reshape(-1) for out in resampler.resample(None))
    if not chunks:
        return np.zeros(0, dtype=np.float32)
    return np.concatenate(chunks).astype(np.float32, copy=False)


def ensure_model(models: Path) -> Path:
    """模型在 models 里就直接用，不在就下载。下载失败以 SpeechUnavailable 停下，说明原因。"""
    path = models / MODEL_FILE
    if path.is_file() and path.stat().st_size == MODEL_SIZE:
        return path
    models.mkdir(parents=True, exist_ok=True)
    for left in models.glob(f"{MODEL_FILE}.*.part"):
        left.unlink(missing_ok=True)  # 上次下载被强行结束（如命令超时被杀），来不及清理的半截文件
    log.warning(
        "第一次转写，先下载 Whisper 模型 %s（约 %d MB）到 %s",
        MODEL_FILE,
        MODEL_SIZE // 1_000_000,
        models,
    )
    try:
        download(MODEL_URL, path, MODEL_SIZE, MODEL_SHA256)
    except (OSError, ValueError, http.client.HTTPException) as e:
        raise SpeechUnavailable(
            f"下载转写模型失败：{e}（{MODEL_URL}）。网络通了重跑同一条命令即可，做好的部分不会重做"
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

    whisper.cpp 自己的日志、进度和释放模型时的那一行都不打到终端：stdout、stderr 只留命令的输出。
    pywhispercpp 连带原生库加载要一会儿，到这里才加载，其他命令不受拖累。
    """
    from pywhispercpp.model import Model
    from pywhispercpp.utils import redirect_stderr

    whisper = Model(str(model), redirect_whispercpp_logs_to=None, print_progress=False)
    (language, _), _ = whisper.auto_detect_language(samples)
    segments = whisper.transcribe(samples, language=language, n_max_text_ctx=0)
    with redirect_stderr(to=None):
        del whisper
    # whisper.cpp 的时间单位是 10 毫秒
    return language, [Line(s.t0 * 10, s.t1 * 10, s.text) for s in segments]
