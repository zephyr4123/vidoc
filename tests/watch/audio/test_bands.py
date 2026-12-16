"""从音轨算能量：三个频段各管一段频率，时间按视频时间轴每 10 毫秒一格。"""

import wave
from pathlib import Path

import numpy as np
import pytest

from tests.conftest import write_track
from vidoc.split.sound.contract import RATE
from vidoc.timeline.ids import Span
from vidoc.watch.audio.impl.bands import measure

# 比 -90 dBFS 还轻：表和图上都记作数字静音
SILENT = 1e-9


def _tone(hz: float, seconds: float, amp: float = 0.5) -> np.ndarray:
    t = np.arange(round(seconds * RATE)) / RATE
    return amp * np.sin(2 * np.pi * hz * t)


@pytest.mark.parametrize(("hz", "band"), [(100, "low"), (1_000, "mid"), (5_000, "high")])
def test_a_pure_tone_lands_in_its_band_only(tmp_path: Path, hz: float, band: str) -> None:
    track = write_track(tmp_path / "t.wav", _tone(hz, 3))
    lv = measure(track, Span(1_000, 2_000))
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
    track = write_track(tmp_path / "t.wav", samples)
    for window in (Span(0, 4_000), Span(2_000, 3_000), Span(2_450, 2_600)):
        lv = measure(track, window)
        assert lv.start_ms == window.start_ms
        k = (2_500 - lv.start_ms) // 10
        assert int(np.argmax(lv.full)) == k, window
        assert max(lv.full[k - 1], lv.full[k + 1]) < lv.full[k] * 1e-6  # 前后两格没有串进来


def test_silence_before_a_hit_stays_silent(tmp_path: Path) -> None:
    """数字静音在任何窗口里都是 0；频段的能量也不会提前好几百毫秒漫到起音之前（直角硬切会）。"""
    samples = np.zeros(6 * RATE)
    at = 3 * RATE
    samples[at : at + RATE // 5] = _tone(60, 0.2, 0.9) * np.exp(-np.arange(RATE // 5) / 800)
    track = write_track(tmp_path / "t.wav", samples)
    for window in (Span(0, 6_000), Span(2_000, 3_100)):
        lv = measure(track, window)
        quiet = (2_900 - window.start_ms) // 10  # 起音前 100 毫秒
        for band in (lv.full, lv.low, lv.mid, lv.high):
            assert max(band[:quiet]) < SILENT, window
        assert lv.low[(3_000 - window.start_ms) // 10] > 0.01  # 底鼓本身在低频


def test_a_zoom_reads_the_same_numbers_as_the_minute_tables(tmp_path: Path) -> None:
    """放大的一段由同样的整分钟块拼出：跨分钟也和每分钟的表逐格相同。"""
    rng = np.random.default_rng(7)
    track = write_track(tmp_path / "t.wav", 0.3 * rng.standard_normal(70 * RATE))
    minutes = [measure(track, Span(0, 60_000)), measure(track, Span(60_000, 70_000))]
    zoom = measure(track, Span(59_500, 60_500))
    for band in ("full", "low", "mid", "high"):
        joined = [*getattr(minutes[0], band)[-50:], *getattr(minutes[1], band)[:50]]
        assert list(getattr(zoom, band)) == joined


def test_a_window_off_the_10_ms_cells_is_a_bug(tmp_path: Path) -> None:
    track = write_track(tmp_path / "t.wav", np.zeros(RATE))
    with pytest.raises(ValueError, match="10 毫秒"):
        measure(track, Span(5, 1_000))


def test_silence_is_zero_power(tmp_path: Path) -> None:
    lv = measure(write_track(tmp_path / "t.wav", np.zeros(RATE)), Span(0, 1_000))
    assert len(lv.full) == 100 and max(lv.full) == 0.0


def test_the_track_written_for_tests_is_what_split_sound_makes(tmp_path: Path) -> None:
    with wave.open(str(write_track(tmp_path / "t.wav", np.zeros(10))), "rb") as w:
        assert (w.getnchannels(), w.getsampwidth(), w.getframerate()) == (1, 2, RATE)
