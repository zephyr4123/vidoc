"""节拍的周期候选：起音的自相关在常见拍速范围里取最强的几个，再细调周期和第一拍。"""

from pathlib import Path

import numpy as np
import pytest

from tests.conftest import write_track
from vidoc.split.sound.contract import RATE
from vidoc.timeline.ids import Span
from vidoc.watch.audio.impl.bands import measure
from vidoc.watch.audio.impl.tempo import candidates


def _pulses(every_cells: float, first_cell: float, cells: int, seed: int = 3) -> list[float]:
    """每隔 every_cells 格一下 30 dB 的起音，其余是 0–3 dB 的杂音。"""
    rise = np.random.default_rng(seed).uniform(0, 3, cells)
    for t in np.arange(first_cell, cells, every_cells):
        rise[round(t)] = 30.0
    return [float(x) for x in rise]


def test_the_beat_and_its_grid_are_among_the_candidates() -> None:
    """150 BPM 是每 40 格一拍；第一拍在这一段的第 7 格，即 60.07 秒。"""
    found = candidates(_pulses(40, 7, 6_000), start_ms=60_000)
    assert 1 <= len(found) <= 3
    beat = min(found, key=lambda t: abs(t.bpm - 150))
    assert beat.bpm == pytest.approx(150, abs=0.05)
    assert beat.first_ms == pytest.approx(60_070, abs=2)
    assert [t.strength for t in found] == sorted((t.strength for t in found), reverse=True)
    assert all(t.strength > 0 for t in found)  # 负相关说明这个周期上不重复，不算候选


def test_a_tempo_off_the_10_ms_cells_is_measured_finer_than_a_cell() -> None:
    """135 BPM 一拍 44.44 格：自相关只到整格（约 136 BPM），细调后到 0.05 BPM 以内。"""
    found = candidates(_pulses(6_000 / 135, 12.5, 6_000), start_ms=0)
    assert min(abs(t.bpm - 135) for t in found) < 0.05


def test_a_click_track_through_the_bands(tmp_path: Path) -> None:
    """从音轨一路算下来：120 BPM 的点击（每 0.5 秒一下，第一下在 0.25 秒）。"""
    samples = np.zeros(30 * RATE)
    burst = np.random.default_rng(5).standard_normal(RATE // 100) * 0.5
    for t in np.arange(0.25, 30, 0.5):
        at = round(t * RATE)
        samples[at : at + burst.size] = burst
    track = write_track(tmp_path / "t.wav", samples)
    found = candidates(measure(track, Span(0, 30_000)).rise, start_ms=0)
    beat = min(found, key=lambda t: abs(t.bpm - 120))
    assert beat.bpm == pytest.approx(120, abs=0.05)
    assert beat.first_ms == pytest.approx(250, abs=10)


def test_no_onsets_no_candidates() -> None:
    assert candidates([0.0] * 6_000, start_ms=0) == []
