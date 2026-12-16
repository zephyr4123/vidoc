"""声音这一步：音轨解成单声道 22050 Hz，第 0 个采样就是画面的 0:00，长度等于片长。

对齐用"咔"来验：每一下在导出音轨里的起点，必须等于它的时间戳换到画面时钟上的时刻。
"""

import wave
from pathlib import Path

import numpy as np
import pytest

from tests.conftest import MakeVideo, export_track
from vidoc import contract_io
from vidoc.split.probe import contract as probe_contract
from vidoc.split.sound import contract as sound_contract

# 1、2、3 秒处各一下 10 毫秒的 1 kHz，其余是静音
CLICKS = (
    "aevalsrc=if(between(t\\,1\\,1.01)+between(t\\,2\\,2.01)+between(t\\,3\\,3.01)"
    "\\,sin(2*PI*1000*t)\\,0):s=44100:d=3.5"
)
PICTURE = "testsrc2=size=160x120:rate=30:duration=4"


def _track(workdir: Path) -> tuple[np.ndarray, wave.Wave_read]:
    with wave.open(str(workdir / sound_contract.TRACK), "rb") as w:
        samples = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2")
        return samples, w


def _onsets_ms(samples: np.ndarray, rate: int) -> list[float]:
    """每一下"咔"的起点（毫秒）：第一个超过最大幅度四分之一的采样。"""
    loud = np.flatnonzero(np.abs(samples.astype(np.float64)) > np.abs(samples).max() / 4)
    starts = loud[np.concatenate(([True], np.diff(loud) > rate // 5))]
    return [i * 1000 / rate for i in starts]


def test_track_is_mono_22050_16bit_and_as_long_as_the_video(
    plain_mp4: Path, tmp_path: Path
) -> None:
    sound = export_track(plain_mp4, tmp_path / "work")
    samples, w = _track(tmp_path / "work")
    assert (w.getnchannels(), w.getframerate(), w.getsampwidth()) == (1, 22_050, 2)
    source = contract_io.read(tmp_path / "work" / probe_contract.FILE, probe_contract.Source)
    assert samples.size == round(source.duration_ms * 22_050 / 1000) == sound.samples
    assert sound.track == sound_contract.TRACK and sound.rate == 22_050
    assert np.abs(samples).max() > 1000  # 440 Hz 的正弦确实在里面


@pytest.mark.parametrize(
    ("name", "picture_delay", "audio_delay", "codec", "expected_ms"),
    [
        ("late.mkv", "0", "0.3", "pcm_s16le", [1300, 2300, 3300]),
        ("early.mkv", "0.3", "0", "pcm_s16le", [700, 1700, 2700]),
        ("slightly-late.mkv", "0", "0.005", "pcm_s16le", [1005, 2005, 3005]),
        ("late.mp4", "0", "0.3", "aac", [1300, 2300, 3300]),
        ("late.ts", "0", "0.3", "aac", [1300, 2300, 3300]),
    ],
    ids=["声音晚开始，前面补静音", "画面晚开始，裁掉声音开头", "晚 5 毫秒", "MP4 AAC", "MPEG-TS"],
)
def test_sample_zero_is_the_first_picture(
    make_video: MakeVideo,
    tmp_path: Path,
    name: str,
    picture_delay: str,
    audio_delay: str,
    codec: str,
    expected_ms: list[int],
) -> None:
    video = make_video(
        name,
        "-itsoffset", picture_delay, "-f", "lavfi", "-i", PICTURE,
        "-itsoffset", audio_delay, "-f", "lavfi", "-i", CLICKS,
        "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", codec,
    )  # fmt: skip
    sound = export_track(video, tmp_path / "work")
    samples, _ = _track(tmp_path / "work")
    assert _onsets_ms(samples, sound.rate) == pytest.approx(expected_ms, abs=2)


@pytest.mark.parametrize("name", ["gap.mkv", "gap.mp4"])
def test_a_gap_in_the_audio_timestamps_stays_a_gap(
    make_video: MakeVideo, tmp_path: Path, name: str
) -> None:
    """音轨中途断了 0.5 秒（录屏丢音、拼接）：断档后的声音仍在它时间戳的位置，中间补静音。"""
    video = make_video(
        name, "-f", "lavfi", "-i", PICTURE, "-f", "lavfi", "-i", CLICKS,
        "-af", "asetpts='if(gte(T,1.5),PTS+0.5/TB,PTS)'",
        "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
    )  # fmt: skip
    sound = export_track(video, tmp_path / "work")
    samples, _ = _track(tmp_path / "work")
    assert _onsets_ms(samples, sound.rate) == pytest.approx([1000, 2500, 3500], abs=2)


def test_the_default_audio_track_is_the_one_used(make_video: MakeVideo, tmp_path: Path) -> None:
    """有几条音轨时用标了默认的那条，和播放器、ffmpeg 一样。"""
    video = make_video(
        "two.mkv", "-f", "lavfi", "-i", PICTURE, "-f", "lavfi", "-i", "anullsrc=d=3.5",
        "-f", "lavfi", "-i", CLICKS, "-map", "0:v", "-map", "1:a", "-map", "2:a",
        "-disposition:a:0", "0", "-disposition:a:1", "default",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "pcm_s16le",
    )  # fmt: skip
    sound = export_track(video, tmp_path / "work")
    samples, _ = _track(tmp_path / "work")
    assert _onsets_ms(samples, sound.rate) == pytest.approx([1000, 2000, 3000], abs=2)


def test_stereo_is_mixed_down(make_video: MakeVideo, tmp_path: Path) -> None:
    video = make_video(
        "stereo.mov",
        "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=30:duration=1",
        "-f", "lavfi", "-i", "sine=frequency=440:duration=1:sample_rate=48000",
        "-ac", "2", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "pcm_s16le",
    )  # fmt: skip
    export_track(video, tmp_path / "work")
    samples, w = _track(tmp_path / "work")
    assert w.getnchannels() == 1 and np.abs(samples).max() > 1000


def test_calling_it_on_a_video_without_audio_is_a_bug(silent_mp4: Path, tmp_path: Path) -> None:
    """调用方先看 source.has_audio：没有音轨还调用是代码写错了，不留下 audio/。"""
    with pytest.raises(RuntimeError, match="没有音轨"):
        export_track(silent_mp4, tmp_path / "work")
    assert not (tmp_path / "work" / "audio").exists()


TONE = "aevalsrc=0.1*sin(2*PI*1000*t)|0.1*sin(2*PI*1000*t):s=48000:d=4"


def test_loudness_is_measured_on_the_original_channels(
    make_video: MakeVideo, tmp_path: Path
) -> None:
    """EBU R128 测原始音轨的全部声道，不测导出的单声道：两声道各一个振幅 0.1 的 1 kHz 正弦是
    -20 LUFS；拿单声道测会读成 -23。"""
    video = make_video(
        "tone.mov", "-f", "lavfi", "-i", PICTURE, "-f", "lavfi", "-i", TONE,
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "pcm_s16le",
    )  # fmt: skip
    loudness = export_track(video, tmp_path / "work").loudness
    assert loudness is not None
    assert loudness.integrated_lufs == pytest.approx(-20.0, abs=0.2)
    assert loudness.true_peak_dbtp == pytest.approx(-20.0, abs=0.3)
    assert loudness.range_lu == pytest.approx(0.0, abs=0.5)


def test_digital_silence_has_no_peak(make_video: MakeVideo, tmp_path: Path) -> None:
    video = make_video(
        "hush.mov", "-f", "lavfi", "-i", PICTURE, "-f", "lavfi", "-i", "anullsrc=d=4",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "pcm_s16le",
    )  # fmt: skip
    loudness = export_track(video, tmp_path / "work").loudness
    assert loudness is not None and loudness.true_peak_dbtp is None
    assert loudness.integrated_lufs == pytest.approx(-70.0)  # 全被门限挡掉：R128 记作 -70


def test_a_track_shorter_than_one_block_has_no_loudness(
    make_video: MakeVideo, tmp_path: Path
) -> None:
    """R128 的一个测量块是 0.4 秒：0.2 秒的响声测不出，为空；不能记成 -70（那是几乎没有声音）。"""
    video = make_video(
        "blip.mov", "-f", "lavfi", "-i", PICTURE, "-f", "lavfi",
        "-i", "aevalsrc=0.5*sin(2*PI*1000*t):s=48000:d=0.2",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "pcm_s16le",
    )  # fmt: skip
    assert export_track(video, tmp_path / "work").loudness is None
