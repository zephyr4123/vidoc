"""识别用的音频：对齐好的音轨换成 16 kHz 单声道浮点，两个引擎共用。"""

from pathlib import Path

import numpy as np
import pytest

from tests.conftest import write_track
from vidoc.split.speech.impl.pyav_16k import SAMPLE_RATE, load

SECONDS = 3


def test_load_gives_16k_mono_float_samples(tmp_path: Path) -> None:
    t = np.arange(SECONDS * 22_050) / 22_050
    samples = load(write_track(tmp_path / "track.wav", 0.5 * np.sin(2 * np.pi * 440 * t)))
    assert samples.dtype == np.float32 and samples.ndim == 1
    assert abs(len(samples) - SECONDS * SAMPLE_RATE) < 100
    assert float(np.abs(samples).max()) == pytest.approx(0.5, abs=0.02)


def test_load_keeps_the_timeline(tmp_path: Path) -> None:
    """音轨第 0 个采样是画面的 0:00：换采样率之后，1 秒处的一下还在 1 秒，识别的时间不用再校正。"""
    samples = np.zeros(SECONDS * 22_050)
    samples[22_050 : 22_050 + 220] = 0.9
    loaded = load(write_track(tmp_path / "track.wav", samples))
    onset = int(np.argmax(np.abs(loaded) > 0.45))
    assert abs(onset - SAMPLE_RATE) <= 16  # 1 毫秒以内


def test_load_of_an_empty_track_is_empty(tmp_path: Path) -> None:
    assert load(write_track(tmp_path / "track.wav", np.zeros(0))).size == 0
