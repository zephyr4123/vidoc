"""转写的外部实现：读音轨、下模型。识别本身要真模型，见 test_whisper_real.py。

conftest 里把 ensure_model、recognize 换成了假的（测试不联网、不下模型）；
这里在模块导入时就拿到了真函数，测的是它们本身。
"""

import hashlib
import http.client
import wave
from pathlib import Path

import numpy as np
import pytest

from vidoc.split.speech.contract import SpeechUnavailable
from vidoc.split.speech.impl import whisper_cpp
from vidoc.split.speech.impl.whisper_cpp import download, ensure_model, load

SECONDS = 3


def _blob(tmp_path: Path, data: bytes) -> tuple[str, int, str]:
    src = tmp_path / "src" / "model.bin"
    src.parent.mkdir()
    src.write_bytes(data)
    return src.as_uri(), len(data), hashlib.sha256(data).hexdigest()


def _track(tmp_path: Path, samples: np.ndarray) -> Path:
    """和 split/sound 导出的一样：22050 Hz、单声道、16 位。"""
    path = tmp_path / "track.wav"
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(22_050)
        w.writeframes((samples * 32767).astype("<i2").tobytes())
    return path


def test_load_gives_16k_mono_float_samples(tmp_path: Path) -> None:
    t = np.arange(SECONDS * 22_050) / 22_050
    samples = load(_track(tmp_path, 0.5 * np.sin(2 * np.pi * 440 * t)))
    assert samples.dtype == np.float32 and samples.ndim == 1
    assert abs(len(samples) - SECONDS * whisper_cpp.SAMPLE_RATE) < 100
    assert float(np.abs(samples).max()) == pytest.approx(0.5, abs=0.02)


def test_load_keeps_the_timeline(tmp_path: Path) -> None:
    """音轨第 0 个采样是画面的 0:00：换采样率之后，1 秒处的一下还在 1 秒，识别的时间不用再校正。"""
    samples = np.zeros(SECONDS * 22_050)
    samples[22_050 : 22_050 + 220] = 0.9
    loaded = load(_track(tmp_path, samples))
    onset = int(np.argmax(np.abs(loaded) > 0.45))
    assert abs(onset - whisper_cpp.SAMPLE_RATE) <= 16  # 1 毫秒以内


def test_load_of_an_empty_track_is_empty(tmp_path: Path) -> None:
    assert load(_track(tmp_path, np.zeros(0))).size == 0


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
