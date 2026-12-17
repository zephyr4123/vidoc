"""识别用的音频：对齐好的音轨解成单声道浮点、截出要听的一段，采样率由引擎定。"""

from pathlib import Path

import numpy as np
import pytest

from tests.conftest import write_track
from vidoc.split.sound import contract as sound_contract
from vidoc.split.speech.impl.pyav_mono import load
from vidoc.timeline.ids import Span

SECONDS = 3
RATE = sound_contract.RATE
WHOLE = Span(0, SECONDS * 1000)


def test_load_resamples_to_the_rate_asked_for(tmp_path: Path) -> None:
    t = np.arange(SECONDS * RATE) / RATE
    samples, rate = load(
        write_track(tmp_path / "t.wav", 0.5 * np.sin(2 * np.pi * 440 * t)), WHOLE, 16_000
    )
    assert rate == 16_000 and samples.dtype == np.float32 and samples.ndim == 1
    assert abs(len(samples) - SECONDS * 16_000) < 100
    assert float(np.abs(samples).max()) == pytest.approx(0.5, abs=0.02)


def test_load_keeps_the_tracks_own_rate_when_none_is_asked_for(tmp_path: Path) -> None:
    samples, rate = load(write_track(tmp_path / "t.wav", np.zeros(SECONDS * RATE)), WHOLE)
    assert rate == RATE and len(samples) == SECONDS * RATE


@pytest.mark.parametrize("rate", [16_000, None])
def test_load_keeps_the_timeline(tmp_path: Path, rate: int | None) -> None:
    """音轨第 0 个采样是画面的 0:00：换采样率之后，1 秒处的一下还在 1 秒，识别的时间不用再校正。"""
    samples = np.zeros(SECONDS * RATE)
    samples[RATE : RATE + 220] = 0.9
    loaded, got = load(write_track(tmp_path / "t.wav", samples), WHOLE, rate)
    onset = int(np.argmax(np.abs(loaded) > 0.45))
    assert abs(onset - got) <= got // 1000  # 1 毫秒以内


def test_load_cuts_out_the_span_heard(tmp_path: Path) -> None:
    """只听一段：第 0 个采样是这一段的开头。"""
    samples = np.zeros(SECONDS * RATE)
    samples[RATE * 3 // 2 : RATE * 3 // 2 + 220] = 0.9
    loaded, rate = load(write_track(tmp_path / "t.wav", samples), Span(1_000, 2_500))
    assert len(loaded) == RATE * 3 // 2
    assert abs(int(np.argmax(np.abs(loaded) > 0.45)) - rate // 2) <= rate // 1000


@pytest.mark.parametrize("rate", [16_000, None])
def test_a_span_is_what_the_whole_track_has_there(tmp_path: Path, rate: int | None) -> None:
    """只听一段时解到段尾就停、只留这一段：和整条解完再截出来的逐字节相同，whisper 听到的不变。"""
    noise = np.random.default_rng(0).uniform(-0.5, 0.5, SECONDS * RATE)
    track = write_track(tmp_path / "t.wav", noise)
    whole, got = load(track, WHOLE, rate)
    for span in (Span(0, 1), Span(1_234, 2_345), Span(2_900, 9_000)):
        part, _ = load(track, span, rate)
        cut = whole[span.start_ms * got // 1000 : span.end_ms * got // 1000]
        assert part.tobytes() == cut.tobytes(), span


def test_load_of_an_empty_track_is_empty(tmp_path: Path) -> None:
    assert load(write_track(tmp_path / "t.wav", np.zeros(0)), WHOLE)[0].size == 0
