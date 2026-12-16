"""声音这一步：音轨解成单声道 22050 Hz，第 0 个采样就是画面的 0:00，长度等于片长。

对齐用一下"咔"来验：它在音轨里的时刻加上两条流的起点差，必须等于它在导出音轨里的时刻。
"""

import wave
from pathlib import Path

import numpy as np
import pytest

from tests.conftest import MakeVideo
from vidoc import contract_io
from vidoc.split.probe import contract as probe_contract
from vidoc.split.probe import step as probe_step
from vidoc.split.sound import contract as sound_contract
from vidoc.split.sound import step as sound_step

# 音轨里 1.0 秒处 30 毫秒的 1 kHz，其余是静音
CLICK = "aevalsrc=if(between(t\\,1\\,1.03)\\,sin(2*PI*1000*t)\\,0):s=44100:d=2.5"


def _prepare(video: Path, workdir: Path) -> sound_contract.Sound:
    (workdir / ".state").mkdir(parents=True)
    probe_step.run(video, "fp", workdir)
    return sound_step.run(workdir)


def _track(workdir: Path) -> tuple[np.ndarray, wave.Wave_read]:
    with wave.open(str(workdir / sound_contract.TRACK), "rb") as w:
        samples = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2")
        return samples, w


def _loudest_ms(samples: np.ndarray, rate: int) -> int:
    """最响的 10 毫秒在哪（毫秒）。"""
    hop = rate // 100
    n = samples.size // hop
    energy = (samples[: n * hop].astype(np.float64).reshape(n, hop) ** 2).sum(axis=1)
    return int(np.argmax(energy)) * 10


def test_track_is_mono_22050_16bit_and_as_long_as_the_video(
    plain_mp4: Path, tmp_path: Path
) -> None:
    sound = _prepare(plain_mp4, tmp_path / "work")
    samples, w = _track(tmp_path / "work")
    assert (w.getnchannels(), w.getframerate(), w.getsampwidth()) == (1, 22_050, 2)
    source = contract_io.read(tmp_path / "work" / probe_contract.FILE, probe_contract.Source)
    assert samples.size == round(source.duration_ms * 22_050 / 1000) == sound.samples
    assert sound.track == sound_contract.TRACK and sound.rate == 22_050
    assert np.abs(samples).max() > 1000  # 440 Hz 的正弦确实在里面


@pytest.mark.parametrize(
    ("video_delay", "audio_delay", "expected_ms"),
    [("0", "0.3", 1300), ("0.3", "0", 700)],
    ids=["声音晚开始，前面补静音", "画面晚开始，声音开头裁掉"],
)
def test_sample_zero_is_the_first_picture(
    make_video: MakeVideo,
    tmp_path: Path,
    video_delay: str,
    audio_delay: str,
    expected_ms: int,
) -> None:
    video = make_video(
        "offset.mp4",
        "-itsoffset", video_delay, "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=30:duration=3",
        "-itsoffset", audio_delay, "-f", "lavfi", "-i", CLICK,
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
    )  # fmt: skip
    sound = _prepare(video, tmp_path / "work")
    samples, _ = _track(tmp_path / "work")
    assert abs(_loudest_ms(samples, sound.rate) - expected_ms) <= 30
    assert abs(sound.offset_ms - (expected_ms - 1000)) <= 30


def test_stereo_is_mixed_down_and_source_format_is_recorded(
    make_video: MakeVideo, tmp_path: Path
) -> None:
    video = make_video(
        "stereo.mov",
        "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=30:duration=1",
        "-f", "lavfi", "-i", "sine=frequency=440:duration=1:sample_rate=48000",
        "-ac", "2", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "pcm_s16le",
    )  # fmt: skip
    sound = _prepare(video, tmp_path / "work")
    _, w = _track(tmp_path / "work")
    assert w.getnchannels() == 1
    assert (sound.source_rate, sound.source_channels) == (48_000, 2)


def test_video_without_audio_has_no_track(make_video: MakeVideo, tmp_path: Path) -> None:
    silent = make_video(
        "silent.mp4",
        "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=30:duration=1",
        "-c:v", "libx264", "-pix_fmt", "yuv420p",
    )  # fmt: skip
    with pytest.raises(sound_contract.NoAudio):
        _prepare(silent, tmp_path / "work")
    assert not (tmp_path / "work" / sound_contract.TRACK).exists()
