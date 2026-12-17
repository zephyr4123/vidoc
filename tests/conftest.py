"""测试用的小视频：现场用 ffmpeg 生成，只用来验证代码行为，不用来评估切分效果。"""

import base64
import io
import json
import shutil
import subprocess
import threading
import wave
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import av
import numpy as np
import pytest

from vidoc.split.probe import step as probe_step
from vidoc.split.sound import contract as sound_contract
from vidoc.split.sound import step as sound_step
from vidoc.split.speech.contract import SpeechUnavailable
from vidoc.split.speech.core import Line
from vidoc.split.speech.impl import doubao, whisper_cpp

MakeVideo = Callable[..., Path]


@pytest.fixture
def make_video(tmp_path: Path) -> MakeVideo:
    if shutil.which("ffmpeg") is None:
        pytest.skip("本机没有 ffmpeg，无法生成测试视频")

    def make(name: str, *args: str) -> Path:
        out = tmp_path / name
        cmd = ["ffmpeg", "-v", "error", "-y", *args, str(out)]
        subprocess.run(cmd, check=True)
        return out

    return make


@pytest.fixture
def plain_mp4(make_video: MakeVideo) -> Path:
    """3 秒、30 帧、带音轨的普通 MP4。"""
    return make_video(
        "plain.mp4",
        "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=30:duration=3",
        "-f", "lavfi", "-i", "sine=frequency=440:duration=3",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest",
    )  # fmt: skip


@pytest.fixture
def silent_mp4(make_video: MakeVideo) -> Path:
    """2 秒、没有音轨的 MP4。"""
    return make_video(
        "silent.mp4",
        "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=30:duration=2",
        "-c:v", "libx264", "-pix_fmt", "yuv420p",
    )  # fmt: skip


@pytest.fixture(autouse=True, scope="session")
def chart_cache(tmp_path_factory: pytest.TempPathFactory) -> Iterator[None]:
    """画图的字体缓存放进测试的临时目录：直接画图的测试不经过 cli（cli 把它设到 ~/.vidoc 里），
    不能让 matplotlib 写进开发者真实的家目录。"""
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("MPLCONFIGDIR", str(tmp_path_factory.mktemp("matplotlib")))
        yield


def write_track(path: Path, samples: np.ndarray) -> Path:
    """写一条和 split/sound 导出的一样的音轨（22050 Hz、单声道、16 位）。samples 取 -1 到 1。"""
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sound_contract.RATE)
        w.writeframes((samples * 32767).astype("<i2").tobytes())
    return path


def export_track(video: Path, work: Path) -> sound_contract.Sound:
    """像 vidoc audio 一样先取材、再导出对齐画面的音轨。"""
    (work / ".state").mkdir(parents=True)
    probe_step.run(video, "fp", work)
    return sound_step.run(work, video)


@pytest.fixture
def vidoc_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """一个隔离的 vidoc 家目录，测试不碰真实的 ~/.vidoc/。"""
    home = tmp_path / "vidoc-home"
    monkeypatch.setenv("VIDOC_HOME", str(home))
    return home


def beat_cells(table: str) -> dict[str, str]:
    """声音表里每行的"拍"一格（没有拍为空），按行首的时间。拍列在"起"（和"画"）之后；空格读不出
    位置，所以按列数取。"""
    head, *body = table.split("```text\n")[1].split("```")[0].splitlines()
    assert head.split()[-1] == "拍", head
    skip = len(head.split()) - 1
    cells = {}
    for line in body:
        time, *rest = line.split()
        beat = [x for x in rest[skip - 1 :] if "█" not in x]
        cells[time] = beat[0] if beat else ""
    return cells


def only_video(home: Path) -> Path:
    """家目录里唯一一个视频的产物目录。"""
    dirs = sorted((home / "videos").iterdir())
    assert len(dirs) == 1, dirs
    return dirs[0]


@dataclass
class FakeWhisper:
    """测试里替代真的 Whisper：不联网、不下模型，有声音就"听到"固定的几句话。

    真模型的识别在 tests/split/speech/test_whisper_real.py 里测，真实视频上的效果用全局命令实测。
    """

    language: str | None = "en"
    lines: list[Line] = field(
        default_factory=lambda: [Line(0, 1_000, "hello from the fake whisper")]
    )
    # 设了就模拟模型准备失败（如断网），值是失败原因
    unavailable: str | None = None
    models_asked: int = 0
    recognized: int = 0
    # 每次听了多少个采样（16 kHz）、给了什么语言提示
    heard_samples: list[int] = field(default_factory=list)
    languages_asked: list[str | None] = field(default_factory=list)


@pytest.fixture(autouse=True)
def no_proxy_for_this_machine(monkeypatch: pytest.MonkeyPatch) -> None:
    """测试里连的是本机的假服务：开发机设了 http_proxy 也不能让请求绕到代理上去。"""
    monkeypatch.setenv("no_proxy", "127.0.0.1")


@pytest.fixture(autouse=True)
def fake_whisper(monkeypatch: pytest.MonkeyPatch) -> FakeWhisper:
    fake = FakeWhisper()

    def ensure_model(models: Path) -> Path:
        fake.models_asked += 1
        if fake.unavailable:
            raise SpeechUnavailable(fake.unavailable)
        return models / whisper_cpp.MODEL_FILE

    def transcribe(
        samples: np.ndarray, language: str | None, model: Path
    ) -> tuple[str | None, list[Line]]:
        fake.recognized += 1
        fake.heard_samples.append(samples.size)
        fake.languages_asked.append(language)
        return language or fake.language, list(fake.lines)

    monkeypatch.setattr(whisper_cpp, "ensure_model", ensure_model)
    monkeypatch.setattr(whisper_cpp, "transcribe", transcribe)
    return fake


@dataclass
class FakeDoubao:
    """测试里替代豆包语音：本机 127.0.0.1 上的一个小 HTTP 服务，照真接口的样子收提交、答查询
    （接口见 split/speech/impl/doubao.py）。真服务的识别效果由用户用全局命令实测。"""

    utterances: list[dict[str, Any]] = field(
        default_factory=lambda: [
            {"start_time": 100, "end_time": 900, "text": "hello from the fake doubao"}
        ]
    )
    # 回几次"还在处理"之后才给结果
    busy: int = 1
    # 设了就在给结果时改回这个状态码、不带结果（模拟静音、处理失败）
    query_code: str | None = None
    # 给结果时整段的文字：真服务和按句的结果一起给，这里默认空着
    text: str = ""
    # 设了就拒绝提交：HTTP 状态、状态码、说明（模拟密钥不对、没开通）
    refuse: tuple[int, str, str] | None = None
    submitted: list[dict[str, Any]] = field(default_factory=list)
    # 每次请求的路径和请求头
    requests: list[tuple[str, dict[str, str]]] = field(default_factory=list)
    queries: int = 0

    def heard_seconds(self) -> float:
        """最近一次提交传上来的音频有多长。"""
        samples, rate = self._heard()
        return samples / rate

    def heard_rate(self) -> int:
        """最近一次提交传上来的音频的采样率。"""
        return self._heard()[1]

    def _heard(self) -> tuple[int, int]:
        """解开最近一次提交里 base64 的 MP3：采样数和采样率。"""
        data = base64.b64decode(self.submitted[-1]["audio"]["data"])
        with av.open(io.BytesIO(data), mode="r") as container:
            stream = container.streams.audio[0]
            samples = sum(frame.samples for frame in container.decode(stream))
            return samples, stream.codec_context.sample_rate


@pytest.fixture
def fake_doubao(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeDoubao]:
    fake = FakeDoubao()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            raw = self.rfile.read(int(self.headers.get("Content-Length", "0")))
            body = json.loads(raw or b"{}")
            fake.requests.append((self.path, dict(self.headers)))
            if self.path.endswith("/submit"):
                fake.submitted.append(body)
                if fake.refuse:
                    self._answer(*fake.refuse, {})
                else:
                    self._answer(200, "20000000", "OK", {})
            elif self.path.endswith("/query"):
                fake.queries += 1
                if fake.queries <= fake.busy:
                    self._answer(200, "20000001", "Processing", {})
                elif fake.query_code:
                    self._answer(200, fake.query_code, "not done", {})
                else:
                    said = {"text": fake.text, "utterances": fake.utterances}
                    self._answer(200, "20000000", "OK", {"result": said})
            else:
                self._answer(404, "0", "no such path", {})

        def _answer(self, http: int, code: str, message: str, payload: dict[str, Any]) -> None:
            data = json.dumps(payload).encode()
            self.send_response(http)
            self.send_header("X-Api-Status-Code", code)
            self.send_header("X-Api-Message", message)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    # 默认每 0.5 秒才看一次要不要停，每个测试收尾都要白等这么久
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
    )
    thread.start()
    url = f"http://127.0.0.1:{server.server_port}/api/v3/auc/bigmodel"
    monkeypatch.setattr(doubao, "URL", url)
    monkeypatch.setattr(doubao, "POLL_SECONDS", 0.0)
    yield fake
    server.shutdown()
    server.server_close()
    thread.join()


def put_key(
    keys: Path, text: str = "VOLC_SPEECH_API_KEY=test-key-123\n", mode: int = 0o600
) -> Path:
    """在 keys 目录里放一份豆包语音的密钥文件。"""
    keys.mkdir(parents=True, exist_ok=True)
    path = keys / "doubao.env"
    path.write_text(text, encoding="utf-8")
    path.chmod(mode)
    return path
