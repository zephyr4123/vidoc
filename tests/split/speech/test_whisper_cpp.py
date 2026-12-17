"""本地引擎 whisper.cpp：下模型、交给 whisper 的参数、它自己的输出习惯。识别本身要真模型，见
test_whisper_real.py。

conftest 里把 ensure_model、transcribe 换成了假的（测试不联网、不下模型）；
这里在模块导入时就拿到了真函数，测的是它们本身。
"""

import hashlib
import http.client
from pathlib import Path
from typing import ClassVar

import numpy as np
import pytest

from vidoc.split.speech.contract import SpeechUnavailable
from vidoc.split.speech.impl import whisper_cpp
from vidoc.split.speech.impl.whisper_cpp import download, ensure_model, languages, transcribe


def _blob(tmp_path: Path, data: bytes) -> tuple[str, int, str]:
    src = tmp_path / "src" / "model.bin"
    src.parent.mkdir()
    src.write_bytes(data)
    return src.as_uri(), len(data), hashlib.sha256(data).hexdigest()


def test_download_lands_whole_or_not_at_all(tmp_path: Path) -> None:
    url, size, sha = _blob(tmp_path, b"ggml model bytes")
    dest = tmp_path / "models" / "m.bin"
    dest.parent.mkdir()
    download(url, dest, size, sha)
    assert dest.read_bytes() == b"ggml model bytes"
    assert sorted(p.name for p in dest.parent.iterdir()) == ["m.bin"]


def test_download_rejects_a_wrong_file_and_leaves_nothing(tmp_path: Path) -> None:
    url, size, _ = _blob(tmp_path, b"an error page, not a model")
    dest = tmp_path / "models" / "m.bin"
    dest.parent.mkdir()
    with pytest.raises(ValueError, match="SHA-256"):
        download(url, dest, size, "0" * 64)
    assert list(dest.parent.iterdir()) == []


def test_model_is_fetched_into_the_vidoc_models_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    url, size, sha = _blob(tmp_path, b"small model")
    monkeypatch.setattr(whisper_cpp, "MODEL_URL", url)
    monkeypatch.setattr(whisper_cpp, "MODEL_SIZE", size)
    monkeypatch.setattr(whisper_cpp, "MODEL_SHA256", sha)
    models = tmp_path / "vidoc-home" / "models"
    path = ensure_model(models)
    assert path == models / whisper_cpp.MODEL_FILE
    assert path.read_bytes() == b"small model"
    assert sorted(p.name for p in models.iterdir()) == [whisper_cpp.MODEL_FILE]


def test_model_already_there_is_not_fetched_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    models = tmp_path / "models"
    models.mkdir()
    (models / whisper_cpp.MODEL_FILE).write_bytes(b"12345")
    monkeypatch.setattr(whisper_cpp, "MODEL_SIZE", 5)

    def no_network(*_: object) -> None:
        raise AssertionError("模型已经在了，不该再下载")

    monkeypatch.setattr(whisper_cpp, "download", no_network)
    assert ensure_model(models) == models / whisper_cpp.MODEL_FILE


def test_model_that_cannot_be_fetched_stops_with_a_clear_reason(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(whisper_cpp, "MODEL_URL", (tmp_path / "nowhere.bin").as_uri())
    models = tmp_path / "models"
    with pytest.raises(SpeechUnavailable, match="下载转写模型失败"):
        ensure_model(models)
    assert list(models.iterdir()) == []


def test_a_download_cut_off_mid_way_stops_with_a_clear_reason(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """分块传输的下载中途断开抛 http.client.IncompleteRead（不是 OSError）：同样说明原因停下。"""

    def cut_off(*_: object) -> None:
        raise http.client.IncompleteRead(b"half")

    monkeypatch.setattr(whisper_cpp, "download", cut_off)
    with pytest.raises(SpeechUnavailable, match="下载转写模型失败"):
        ensure_model(tmp_path / "models")


def test_leftovers_of_a_killed_download_are_cleared(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """下载被强行结束（如命令超时被杀）来不及清理半截文件：下次下载前清掉，不越积越多。"""
    url, size, sha = _blob(tmp_path, b"small model")
    monkeypatch.setattr(whisper_cpp, "MODEL_URL", url)
    monkeypatch.setattr(whisper_cpp, "MODEL_SIZE", size)
    monkeypatch.setattr(whisper_cpp, "MODEL_SHA256", sha)
    models = tmp_path / "models"
    models.mkdir()
    (models / f"{whisper_cpp.MODEL_FILE}.4242.part").write_bytes(b"half")
    ensure_model(models)
    assert sorted(p.name for p in models.iterdir()) == [whisper_cpp.MODEL_FILE]


class _Segment:
    def __init__(self, t0: int, t1: int, text: str) -> None:
        self.t0, self.t1, self.text = t0, t1, text


class _Whisper:
    """替代 pywhispercpp 的 Model：记下转写时传进来的参数和有没有自己认语言，给出几句话。"""

    asked: ClassVar[dict[str, object]] = {}
    detected: ClassVar[int] = 0
    said: ClassVar[list[_Segment]] = [_Segment(150, 420, "第一句")]

    def __init__(self, model: str, **options: object) -> None:
        pass

    def auto_detect_language(
        self, samples: np.ndarray
    ) -> tuple[tuple[str, float], dict[str, float]]:
        _Whisper.detected += 1
        return ("zh", 0.9), {}

    def transcribe(self, samples: np.ndarray, **params: object) -> list[_Segment]:
        _Whisper.asked = params
        return list(_Whisper.said)


@pytest.fixture
def fake_model(monkeypatch: pytest.MonkeyPatch) -> type[_Whisper]:
    import pywhispercpp.model

    monkeypatch.setattr(pywhispercpp.model, "Model", _Whisper)
    monkeypatch.setattr(_Whisper, "asked", {})
    monkeypatch.setattr(_Whisper, "detected", 0)
    monkeypatch.setattr(_Whisper, "said", [_Segment(150, 420, "第一句")])
    return _Whisper


def test_text_from_one_window_is_not_carried_into_the_next(
    fake_model: type[_Whisper], tmp_path: Path
) -> None:
    """whisper 每 30 秒一个窗口：默认把前面识别出的字当提示带进下一个窗口，一句错了就一路复读、
    时间跟着漂（长录音上的实测见架构文档第 5 节）。每个窗口只听它自己。不给语言就先自己认。"""
    language, lines = transcribe(np.zeros(16_000, dtype=np.float32), None, tmp_path / "model.bin")
    assert fake_model.asked == {"language": "zh", "n_max_text_ctx": 0}
    assert fake_model.detected == 1
    # whisper.cpp 的时间单位是 10 毫秒
    assert language == "zh" and [(x.start_ms, x.end_ms, x.text) for x in lines] == [
        (1_500, 4_200, "第一句")
    ]


def test_a_language_given_is_listened_for_without_guessing(
    fake_model: type[_Whisper], tmp_path: Path
) -> None:
    """whisper 自己认语言只听开头 30 秒：英文开场、韩语采访的片子整片被当成英语。给了就按它听。"""
    language, _ = transcribe(np.zeros(16_000, dtype=np.float32), "ko", tmp_path / "model.bin")
    assert fake_model.asked == {"language": "ko", "n_max_text_ctx": 0}
    assert fake_model.detected == 0 and language == "ko"


def test_lines_that_only_name_a_sound_are_not_speech(
    fake_model: type[_Whisper], tmp_path: Path
) -> None:
    """whisper 把没人说话的段落标成 [BLANK_AUDIO]、(upbeat music)、♪：不是人声，不算句子。"""
    fake_model.said = [
        _Segment(0, 100, "[BLANK_AUDIO]"), _Segment(100, 200, " (upbeat music) "),
        _Segment(200, 300, "♪ ♪"), _Segment(300, 400, "（音乐）"), _Segment(400, 500, "【掌声】"),
        _Segment(500, 600, "(laughs) 你好"), _Segment(600, 700, "♪ la la ♪"),
    ]  # fmt: skip
    _, lines = transcribe(np.zeros(16_000, dtype=np.float32), None, tmp_path / "model.bin")
    assert [x.text for x in lines] == ["(laughs) 你好", "♪ la la ♪"]


def test_languages_are_the_codes_the_small_model_knows() -> None:
    """yue 是 large-v3 才有的语言标记：small 上会撞上翻译的标记、转出乱码，不放行。"""
    known = languages()
    assert {"zh", "en", "ko", "ja"} <= set(known)
    assert "yue" not in known
    assert "xx" not in known
