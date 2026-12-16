"""转写的外部实现：解声音、下模型。识别本身要真模型，见 test_whisper_real.py。

conftest 里把 ensure_model、recognize 换成了假的（测试不联网、不下模型）；
这里在模块导入时就拿到了真函数，测的是它们本身。
"""

import hashlib
from pathlib import Path

import numpy as np
import pytest

from tests.conftest import MakeVideo
from vidoc.split.speech.contract import SpeechUnavailable
from vidoc.split.speech.impl import whisper_cpp
from vidoc.split.speech.impl.whisper_cpp import decode_audio, download, ensure_model

SECONDS = 3


def _blob(tmp_path: Path, data: bytes) -> tuple[str, int, str]:
    src = tmp_path / "src" / "model.bin"
    src.parent.mkdir()
    src.write_bytes(data)
    return src.as_uri(), len(data), hashlib.sha256(data).hexdigest()


def test_decode_audio_gives_16k_mono_float_samples(plain_mp4: Path) -> None:
    samples, offset_ms = decode_audio(plain_mp4, video_index=0)
    assert samples.dtype == np.float32 and samples.ndim == 1
    assert abs(len(samples) - SECONDS * whisper_cpp.SAMPLE_RATE) < 1_000
    assert float(np.abs(samples).max()) > 0.1  # 正弦波，不是静音
    assert abs(offset_ms) < 50


def test_decode_audio_shifts_to_the_video_timeline(make_video: MakeVideo) -> None:
    """声音比画面晚 0.5 秒开始：转写的时间要加上这个差，才和画面的编号对得上。"""
    late = make_video(
        "late.mp4",
        "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=30:duration=3",
        "-itsoffset", "0.5", "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
    )  # fmt: skip
    _, offset_ms = decode_audio(late, video_index=0)
    assert abs(offset_ms - 500) < 50


def test_decode_audio_of_a_silent_video_is_empty(make_video: MakeVideo) -> None:
    silent = make_video(
        "silent.mp4",
        "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=30:duration=1",
        "-c:v", "libx264", "-pix_fmt", "yuv420p",
    )  # fmt: skip
    samples, _ = decode_audio(silent, video_index=0)
    assert samples.size == 0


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
