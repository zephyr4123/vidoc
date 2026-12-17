"""云端引擎：豆包语音「录音文件识别 2.0」（火山引擎，资源 volc.seedasr.auc），按句给时间。

- 要听的音频在内存里压成 16 kHz 单声道 48 kbps 的 MP3（40 分钟约 14.5 MB），base64 放进提交请求，
  不落盘，也不经别的存储；先提交（submit），再隔几秒用同一个任务号问一次结果（query）。官方文档只写了
  传音频链接，内联的 base64 是试用里实测能用的（最长测过 40 分钟），上限没写。MP3 的解码延迟让时间
  晚约 0.03 秒（本机 FFmpeg 解码实测；服务端未验证），比句子起止的精度小，不校正。
- 请求的开关照试用里实测过的那一组：数字规整、标点、按句给时间、分说话人（说话人先不进契约）。
- 不给语言时豆包只认中英文和几种方言，别的语言会被编成中英文而且不报错；给了就按它听（ko 写成
  ko-KR）。
- 密钥只从 ~/.vidoc/keys/doubao.env 读（一行 VOLC_SPEECH_API_KEY=…，可以带 export、引号和
  整行注释），组和其他人有任何权限就不用（600、400 都行）。不读环境变量，不经命令行参数；密钥只放进
  请求头，不进日志和错误信息。
- 没有密钥、断网、被拒（密钥不对、没开通、额度用完）、处理失败、等太久，都以 SpeechUnavailable
  停下，写明原因。
"""

import base64
import http.client
import io
import json
import logging
import re
import time
import urllib.error
import urllib.request
import uuid
from collections.abc import Collection
from pathlib import Path
from typing import Any

import av
import numpy as np

from vidoc.split.speech.contract import SpeechUnavailable, Supplies
from vidoc.split.speech.core import Line
from vidoc.split.speech.impl.pyav_16k import SAMPLE_RATE

log = logging.getLogger(__name__)

NAME = "豆包语音 录音文件识别 2.0，云端"
URL = "https://openspeech.bytedance.com/api/v3/auc/bigmodel"
RESOURCE = "volc.seedasr.auc"
KEY_FILE = "doubao.env"
KEY_NAME = "VOLC_SPEECH_API_KEY"
BIT_RATE = 48_000
POLL_SECONDS = 3.0
# 40 分钟的片子实测 191–225 秒（含排队）；等这么久还没转完就停下，重跑同一条命令会重新提交
WAIT_SECONDS = 30 * 60.0
_REQUEST_TIMEOUT = 120
_DONE, _SILENT = "20000000", "20000003"
_BUSY = {"20000001", "20000002"}  # 处理中、排队中
# 官方文档列的 25 种：ISO 639 代码 → 豆包的写法
LANGUAGES = {
    "zh": "zh-CN", "en": "en-US", "ja": "ja-JP", "id": "id-ID", "es": "es-MX", "pt": "pt-BR",
    "de": "de-DE", "fr": "fr-FR", "ko": "ko-KR", "fil": "fil-PH", "ms": "ms-MY", "th": "th-TH",
    "ar": "ar-SA", "it": "it-IT", "bn": "bn-BD", "el": "el-GR", "nl": "nl-NL", "ru": "ru-RU",
    "tr": "tr-TR", "vi": "vi-VN", "pl": "pl-PL", "ro": "ro-RO", "ne": "ne-NP", "uk": "uk-UA",
    "yue": "yue-CN",
}  # fmt: skip


def languages() -> Collection[str]:
    return LANGUAGES.keys()


def recognize(
    samples: np.ndarray, language: str | None, supplies: Supplies
) -> tuple[str | None, list[Line]]:
    """按什么语言听的（给了才有）和听到的句子，时间相对 samples 的开头。"""
    key = _read_key(supplies.keys / KEY_FILE)
    audio: dict[str, str] = {"data": base64.b64encode(_encode(samples)).decode(), "format": "mp3"}
    if language is not None:
        audio["language"] = LANGUAGES[language]
    task = str(uuid.uuid4())
    body = {
        "user": {"uid": "vidoc"},
        "audio": audio,
        "request": {
            "model_name": "bigmodel", "enable_itn": True, "enable_punc": True,
            "show_utterances": True, "enable_speaker_info": True,
        },
    }  # fmt: skip
    log.info(
        "上传到豆包语音 task=%s seconds=%.1f bytes=%d language=%s",
        task, samples.size / SAMPLE_RATE, len(audio["data"]), audio.get("language"),
    )  # fmt: skip
    code, message, _ = _post("submit", key, task, body)
    if code != _DONE:
        raise SpeechUnavailable(f"豆包语音没有收下转写任务（状态码 {code}：{message}）")
    began = time.monotonic()
    while True:
        code, message, answer = _post("query", key, task, {})
        if code == _DONE:
            lines = _sentences(answer)
            log.info("豆包语音转完 task=%s sentences=%d", task, len(lines))
            return language, lines
        if code == _SILENT:
            return language, []
        if code not in _BUSY:
            raise SpeechUnavailable(f"豆包语音转写失败（状态码 {code}：{message}，任务号 {task}）")
        waited = time.monotonic() - began
        if waited >= WAIT_SECONDS:
            raise SpeechUnavailable(
                f"豆包语音等了 {waited / 60:.0f} 分钟还没转完（任务号 {task}）；"
                "稍后重跑同一条命令会重新提交"
            )
        time.sleep(POLL_SECONDS)


def _read_key(path: Path) -> str:
    """密钥文件里的 VOLC_SPEECH_API_KEY。没有文件、组或其他人有权限、读不了、里面没有这一行、写法
    不对，都停下说清怎么办；提示里不带文件的内容。"""
    how = f"一行 {KEY_NAME}=…，chmod 600 {path}；不要写在命令行里"
    try:
        if not path.is_file():
            raise SpeechUnavailable(
                "没有豆包语音的密钥：在豆包语音控制台建一个 API Key（火山方舟的 ARK Key 用不了），"
                f"写进 {path}（目录不在就先 mkdir -m 700 -p {path.parent}；{how}）"
            )
        if path.stat().st_mode & 0o077:
            raise SpeechUnavailable(f"{path} 组或其他人有权限，没有用它：chmod 600 {path}")
        text = path.read_text(encoding="utf-8-sig")
    except OSError as e:
        raise SpeechUnavailable(f"读不了 {path}：{e.strerror}") from e
    except UnicodeDecodeError as e:
        raise SpeechUnavailable(f"{path} 不是 UTF-8 文本（{how}）") from e
    for raw in text.splitlines():
        line = raw.strip().removeprefix("export ").strip()
        name, sep, value = line.partition("=")
        if sep and name.strip() == KEY_NAME and (key := value.strip().strip("\"'")):
            # 行尾注释、中文引号会混进密钥，发出去才被拒或在请求头里出错：在这里就说清
            if not re.fullmatch(r"[!-~]+", key):
                raise SpeechUnavailable(
                    f"{path} 里的密钥有空格或非 ASCII 字符（行尾注释？中文引号？）："
                    f"一行只写 {KEY_NAME}=密钥"
                )
            return key
    raise SpeechUnavailable(f"{path} 里没有豆包语音的密钥（{how}）")


def _encode(samples: np.ndarray) -> bytes:
    """16 kHz 单声道浮点在内存里压成 MP3。"""
    buffer = io.BytesIO()
    with av.open(buffer, mode="w", format="mp3") as container:
        stream = container.add_stream("libmp3lame", rate=SAMPLE_RATE, layout="mono")
        stream.codec_context.bit_rate = BIT_RATE
        block = SAMPLE_RATE * 10
        for start in range(0, samples.size, block):
            frame = av.AudioFrame.from_ndarray(
                np.ascontiguousarray(samples[None, start : start + block]),
                format="flt",
                layout="mono",
            )
            frame.sample_rate = SAMPLE_RATE
            container.mux(stream.encode(frame))
        container.mux(stream.encode(None))
    return buffer.getvalue()


def _post(action: str, key: str, task: str, body: dict[str, Any]) -> tuple[str, str, Any]:
    """发一个请求，返回状态码、说明和响应体。连不上、被拒都以 SpeechUnavailable 停下。"""
    request = urllib.request.Request(
        f"{URL}/{action}",
        data=json.dumps(body).encode(),
        method="POST",
        headers={
            "Content-Type": "application/json",
            "X-Api-Key": key,
            "X-Api-Resource-Id": RESOURCE,
            "X-Api-Request-Id": task,
            "X-Api-Sequence": "-1",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=_REQUEST_TIMEOUT) as response:
            headers, raw = response.headers, response.read()
    except urllib.error.HTTPError as e:
        code = e.headers.get("X-Api-Status-Code", "") if e.headers else ""
        message = (e.headers.get("X-Api-Message", "") if e.headers else "") or e.reason
        raise SpeechUnavailable(
            f"豆包语音拒绝了请求（HTTP {e.code}，状态码 {code}：{message}）。401、403 多半是密钥"
            "不对（要豆包语音控制台建的 Key，火山方舟的 ARK Key 用不了）、没开通录音文件识别 2.0 或"
            "额度用完"
        ) from e
    except (OSError, http.client.HTTPException) as e:
        raise SpeechUnavailable(f"连不上豆包语音：{e}。网络通了重跑同一条命令即可") from e
    code = headers.get("X-Api-Status-Code", "")
    message = headers.get("X-Api-Message", "")
    try:
        return code, message, json.loads(raw or b"{}")
    except ValueError as e:
        raise SpeechUnavailable(f"豆包语音返回的不是 JSON（状态码 {code}）") from e


def _sentences(answer: Any) -> list[Line]:
    """result.utterances 里每一句的起止（毫秒）和文字。"""
    try:
        result = answer["result"]
        utterances = result.get("utterances") or []
        if not utterances and str(result.get("text", "")).strip():
            raise ValueError("给了文字，没给按句的时间")
        return [Line(int(u["start_time"]), int(u["end_time"]), str(u["text"])) for u in utterances]
    except (KeyError, TypeError, AttributeError, ValueError) as e:
        raise SpeechUnavailable(f"豆包语音返回的结果读不懂：{e!r}") from e
