"""从音轨算能量：三个频段各管一段频率，时间按视频时间轴每 10 毫秒一格。"""

import wave
from pathlib import Path

import numpy as np
import pytest

from vidoc.watch.audio.core import Window
from vidoc.watch.audio.impl.bands import measure

RATE = 22_050


def _write(path: Path, samples: np.ndarray) -> Path:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes((samples * 32767).astype("<i2").tobytes())
    return path


def _tone(hz: float, seconds: float, amp: float = 0.5) -> np.ndarray:
    t = np.arange(round(seconds * RATE)) / RATE
    return amp * np.sin(2 * np.pi * hz * t)


@pytest.mark.parametrize(("hz", "band"), [(100, "low"), (1_000, "mid"), (5_000, "high")])
def test_a_pure_tone_lands_in_its_band_only(tmp_path: Path, hz: float, band: str) -> None:
    track = _write(tmp_path / "t.wav", _tone(hz, 3))
    lv = measure(track, Window(1_000, 2_000))
    mean = {b: float(np.mean(getattr(lv, b))) for b in ("full", "low", "mid", "high")}
    assert mean["full"] == pytest.approx(0.125, rel=0.02)  # 振幅 0.5 的正弦，均方 0.125
    assert mean[band] == pytest.approx(mean["full"], rel=0.02)
    for other in {"low", "mid", "high"} - {band}:
        assert mean[other] < mean["full"] / 1_000


def test_cells_are_on_the_video_timeline(tmp_path: Path) -> None:
    """2.5 秒处有一下正好一格（10 毫秒）长的响声：不管从哪开始分析，它都只在 2.5 秒那一格。"""
    samples = np.zeros(4 * RATE)
    at = round(2.5 * RATE)
    samples[at : at + 220] = _tone(1_000, 0.01, 0.9)[:220]
    track = _write(tmp_path / "t.wav", samples)
    for window in (Window(0, 4_000), Window(2_000, 3_000), Window(2_455, 2_600)):
        lv = measure(track, window)
        loudest = lv.start_ms + 10 * int(np.argmax(lv.full))
        assert loudest == 2_500, window
        k = (2_500 - lv.start_ms) // 10
        assert max(lv.full[k - 1], lv.full[k + 1]) < lv.full[k] * 1e-6  # 前后两格没有串进来
        assert lv.start_ms <= window.start_ms < lv.start_ms + 10


def test_silence_is_zero_power(tmp_path: Path) -> None:
    lv = measure(_write(tmp_path / "t.wav", np.zeros(RATE)), Window(0, 1_000))
    assert len(lv.full) == 100 and max(lv.full) == 0.0
