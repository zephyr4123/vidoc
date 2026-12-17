"""端到端：vidoc audio 按需看声音。browse 不碰声音；音轨、每分钟的图和表、放大的一段、
可选的转写，都在同一条时间轴上。

识别用 conftest 的 FakeWhisper（不联网、不下模型）和 FakeDoubao（本机的假服务，不连真服务）；
真模型的识别见 tests/split/speech/test_whisper_real.py。
"""

import os
import re
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
import pytest

from tests.conftest import FakeDoubao, FakeWhisper, MakeVideo, beat_cells, only_video, put_key
from vidoc import pipeline
from vidoc.cli import main
from vidoc.split.speech.core import Line
from vidoc.split.speech.impl import doubao


def test_browse_leaves_sound_alone(
    plain_mp4: Path, vidoc_home: Path, fake_whisper: FakeWhisper
) -> None:
    assert main(["browse", str(plain_mp4)]) == 0
    work = only_video(vidoc_home)
    assert not (work / "audio").exists()
    assert fake_whisper.models_asked == 0
    readme = (work / "README.md").read_text(encoding="utf-8")
    assert "\n音轨：aac LC · 44.1 kHz 单声道 · " in readme
    assert "audio/" not in readme and "转写" not in readme


def test_audio_charts_each_minute_without_making_the_map(
    plain_mp4: Path,
    vidoc_home: Path,
    fake_whisper: FakeWhisper,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """只看声音不必先拆画面：取材之后直接导出音轨、画图。之后再 browse，取材的结果共用。"""
    assert main(["audio", str(plain_mp4)]) == 0
    work = only_video(vidoc_home)
    assert not (work / "README.md").exists() and not (work / "main").exists()
    audio = work / "audio"
    assert sorted(p.name for p in audio.iterdir()) == ["m0000.md", "m0000.png", "track.wav"]
    out = capsys.readouterr().out
    assert f"音轨：{audio / 'track.wav'}（22050 Hz 单声道，0:03.00）" in out
    assert f"声音图和逐秒表：{audio / 'm0000.png'}、m0000.md 起，共 1 分钟" in out
    assert re.search(r"^最响：0:0\d\.\d\d，-?\d+ dB$", out, re.MULTILINE), out
    loudness = r"^整体响度（EBU R128）：-\d+\.\d LUFS，响度范围 \d+\.\d LU，真峰值 -\d+\.\d dBTP$"
    assert re.search(loudness, out, re.MULTILINE), out
    assert "\n转写：未做（要转写整片，加 --speech、不写时间段）\n" in out
    assert "\n全片节拍候选：不到 10 秒，不估。\n" in out
    assert "\n画面变化：未取（先跑 vidoc browse）\n" in out
    assert fake_whisper.models_asked == 0
    table = (audio / "m0000.md").read_text(encoding="utf-8")
    assert table.startswith("# 第 0 分钟的声音（0:00–0:02）\n")
    assert main(["browse", str(plain_mp4)]) == 0
    assert (work / "README.md").exists() and (audio / "m0000.md").exists()
    # 取过帧，再看声音时画面变化叠进图表：取帧的结果是声音图表的输入，变了就重画
    capsys.readouterr()
    assert main(["audio", str(plain_mp4)]) == 0
    assert "\n画面变化：已叠进图表（每帧新增的信息，字节）\n" in capsys.readouterr().out
    assert "画面变化：已叠进图表" in (audio / "m0000.md").read_text(encoding="utf-8")


def test_deleted_charts_are_drawn_again(plain_mp4: Path, vidoc_home: Path) -> None:
    """audio/ 被删了：音轨重新导出，图表也跟着重画，不因为输入没变就跳过。"""
    assert main(["audio", str(plain_mp4)]) == 0
    audio = only_video(vidoc_home) / "audio"
    for f in audio.iterdir():
        f.unlink()
    audio.rmdir()
    assert main(["audio", str(plain_mp4)]) == 0
    assert sorted(p.name for p in audio.iterdir()) == ["m0000.md", "m0000.png", "track.wav"]


def test_chart_font_cache_stays_in_vidoc_home(plain_mp4: Path, tmp_path: Path) -> None:
    """matplotlib 默认把字体缓存写进 ~/.matplotlib/：vidoc 把它放进 ~/.vidoc/。matplotlib 只在
    进程里第一次加载时读缓存位置，所以在全新的进程里跑一次。"""
    home, root = tmp_path / "home", tmp_path / "vidoc-home"
    home.mkdir()
    env = {k: v for k, v in os.environ.items() if k not in ("MPLCONFIGDIR", "XDG_CACHE_HOME")}
    code = "import sys; from vidoc.cli import main; sys.exit(main(sys.argv[1:]))"
    subprocess.run(
        [sys.executable, "-c", code, "audio", str(plain_mp4)],
        env={**env, "HOME": str(home), "VIDOC_HOME": str(root)}, check=True, capture_output=True,
    )  # fmt: skip
    assert any((root / "env" / "matplotlib").iterdir())
    assert list(home.iterdir()) == []


def test_a_moved_video_is_heard_from_where_it_is_now(
    make_video: MakeVideo, vidoc_home: Path, tmp_path: Path
) -> None:
    """视频挪了位置还是同一个视频（按内容认）：声音从它现在的位置解，不按当初记下的路径。"""
    tone = "-f", "lavfi", "-i", "testsrc2=size=160x120:rate=30:duration=2"
    video = make_video("a.mp4", *tone, "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
                       "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac")  # fmt: skip
    assert main(["browse", str(video)]) == 0
    moved = tmp_path / "moved.mp4"
    video.rename(moved)
    make_video("a.mp4", *tone, "-f", "lavfi", "-i", "anullsrc=d=2",
               "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac")  # fmt: skip
    assert main(["audio", str(moved)]) == 0
    with wave.open(str(only_video(vidoc_home) / "audio" / "track.wav"), "rb") as w:
        samples = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2")
    assert np.abs(samples).max() > 1_000  # 是挪走的那个视频的 440 Hz，不是旧路径上的静音


def test_speech_is_optional_and_remembered_once_done(
    plain_mp4: Path,
    vidoc_home: Path,
    fake_whisper: FakeWhisper,
    capsys: pytest.CaptureFixture[str],
) -> None:
    fake_whisper.language = "zh"
    fake_whisper.lines = [Line(200, 1_400, "第一句"), Line(1_500, 2_600, "第二句")]
    assert main(["audio", str(plain_mp4)]) == 0
    assert not (only_video(vidoc_home) / "audio" / "speech.md").exists()
    capsys.readouterr()
    assert main(["audio", str(plain_mp4), "--speech"]) == 0
    out = capsys.readouterr().out
    assert "转写：2 句（whisper.cpp ggml-small.bin，语言 zh）" in out
    audio = only_video(vidoc_home) / "audio"
    table = (audio / "m0000.md").read_text(encoding="utf-8")
    assert "[1] 0:00.20..0:01.40 第一句" in table and "[2] 0:01.50..0:02.60 第二句" in table
    # 只看人声时读纯转写，不用翻声音表
    assert f"转写全文：{audio / 'speech.md'}\n" in out
    said = (audio / "speech.md").read_text(encoding="utf-8")
    assert "[1] 0:00.20..0:01.40 第一句\n[2] 0:01.50..0:02.60 第二句\n" in said

    assert main(["audio", str(plain_mp4)]) == 0  # 不加 --speech 也带着，不再识别一遍
    assert "转写：2 句" in capsys.readouterr().out
    assert fake_whisper.recognized == 1


def test_speech_reruns_only_when_asked(
    plain_mp4: Path,
    vidoc_home: Path,
    fake_whisper: FakeWhisper,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """转写过的视频，vidoc 更新以后不加 --speech 也不重新识别：旧的句子照样叠在图上，
    模型不在（如断网）也照常出图。要按新版本重新识别，再加一次 --speech。"""
    assert main(["audio", str(plain_mp4), "--speech"]) == 0
    monkeypatch.setattr(pipeline, "code_fingerprint", lambda: "vidoc 更新过")
    fake_whisper.unavailable = "下载转写模型失败：网络不通"
    assert main(["audio", str(plain_mp4)]) == 0
    assert fake_whisper.recognized == 1
    table = (only_video(vidoc_home) / "audio" / "m0000.md").read_text(encoding="utf-8")
    assert "hello from the fake whisper" in table
    assert main(["audio", str(plain_mp4), "--speech"]) == 4


def test_heavy_libraries_load_only_when_used() -> None:
    """每条 vidoc 命令都会导入各步；转写的 pywhispercpp、画图的 matplotlib 只在真用到时才加载。"""
    heavy = "('pywhispercpp', 'matplotlib')"
    code = f"import sys, vidoc.cli; print([m for m in {heavy} if m in sys.modules])"
    run = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert run.stdout.strip() == "[]"


def test_spans_are_zoomed_one_line_each(
    plain_mp4: Path, vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["audio", str(plain_mp4), "0:01..0:02", "0:00.5..0:01"]) == 0
    audio = only_video(vidoc_home) / "audio"
    lines = capsys.readouterr().out.splitlines()
    assert lines[-2:] == [
        f"0:01..0:02 → 0:01.00..0:02.00，每行 0.02 秒  "
        f"{audio / 'r00001000-00002000.png'}  {audio / 'r00001000-00002000.md'}",
        f"0:00.5..0:01 → 0:00.50..0:01.00，每行 0.01 秒  "
        f"{audio / 'r00000500-00001000.png'}  {audio / 'r00000500-00001000.md'}",
    ]


def test_speech_with_spans_listens_to_each_span_on_its_own(
    plain_mp4: Path,
    vidoc_home: Path,
    fake_whisper: FakeWhisper,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """写了时间段，--speech 就只把这几段各自单独转写一遍，从写的那一刻开始听（不按行距对齐）：
    整片不转写；句子的时间仍是全片的；写进这一段另存的放大图表，不覆盖普通的放大。"""
    fake_whisper.lines = [Line(300, 900, "sung bit")]
    assert main(["audio", str(plain_mp4), "0:01.03..0:02", "--speech"]) == 0
    out = capsys.readouterr().out
    work = only_video(vidoc_home)
    assert fake_whisper.heard_samples == [(2_000 - 1_030) * 16]
    assert not (work / ".state" / "speech.json").exists()
    assert not (work / "audio" / "speech.md").exists()
    chart, table = (
        work / "audio" / "r00001020-00002000_s1030.png",
        work / "audio" / "r00001020-00002000_s1030.md",
    )
    status = "转写：这一段从 0:01.03 起单独转写，1 句（whisper.cpp ggml-small.bin，语言 en）"
    assert out.splitlines()[-2:] == [
        f"0:01.03..0:02 → 0:01.02..0:02.00，每行 0.02 秒  {chart}  {table}",
        f"  {status}",
    ]
    text = table.read_text(encoding="utf-8")
    assert f"{status}。" in text and "[1] 0:01.33..0:01.93 sung bit" in text
    assert chart.exists() and not (work / "audio" / "r00001020-00002000.md").exists()


def test_a_span_heard_on_its_own_shows_only_its_own_sentences(
    plain_mp4: Path, vidoc_home: Path, fake_whisper: FakeWhisper
) -> None:
    """整片转写过，单独转写一段的图表里只有这一段自己转出的句子；普通的放大照旧叠着整片的。"""
    assert main(["audio", str(plain_mp4), "--speech"]) == 0
    assert main(["audio", str(plain_mp4), "0:01..0:02", "--speech"]) == 0
    assert main(["audio", str(plain_mp4), "0:00..0:02"]) == 0
    audio = only_video(vidoc_home) / "audio"
    alone = (audio / "r00001000-00002000_s1000.md").read_text(encoding="utf-8")
    assert "[1] 0:01.00..0:02.00 hello" in alone and "0:00.00..0:01.00" not in alone
    whole = (audio / "r00000000-00002000.md").read_text(encoding="utf-8")
    assert "[1] 0:00.00..0:01.00 hello" in whole
    assert fake_whisper.recognized == 2


def test_starts_a_fraction_apart_are_kept_apart(
    plain_mp4: Path, vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """起点只差零点几秒的两次单独转写对齐到同一段放大，结果可能差很多：各存一份，名字带上起点。"""
    assert main(["audio", str(plain_mp4), "0:01..0:02", "0:01.01..0:02", "--speech"]) == 0
    audio = only_video(vidoc_home) / "audio"
    tables = [audio / f"r00001000-00002000_s{ms}.md" for ms in (1_000, 1_010)]
    out = capsys.readouterr().out
    for table, start in zip(tables, ("0:01.00", "0:01.01"), strict=True):
        assert f"从 {start} 起单独转写" in table.read_text(encoding="utf-8")
        assert str(table) in out


def test_a_span_heard_on_its_own_with_a_grid_keeps_both_in_its_name(
    plain_mp4: Path, vidoc_home: Path
) -> None:
    assert main(["audio", str(plain_mp4), "0:01..0:02", "--grid", "120@0:00.25", "--speech"]) == 0
    assert (only_video(vidoc_home) / "audio" / "r00001000-00002000_g120-250_s1000.md").exists()


def test_a_span_cannot_be_heard_without_the_model(
    plain_mp4: Path,
    vidoc_home: Path,
    fake_whisper: FakeWhisper,
    capsys: pytest.CaptureFixture[str],
) -> None:
    fake_whisper.unavailable = "下载转写模型失败：网络不通"
    assert main(["audio", str(plain_mp4), "0:01..0:02", "--speech"]) == 4
    assert "下载转写模型失败：网络不通" in capsys.readouterr().err
    assert (only_video(vidoc_home) / "audio" / "m0000.md").exists()


def test_a_grid_is_marked_on_every_zoom(
    plain_mp4: Path, vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """agent 从节拍候选里选定一个，原样写回 --grid：每段放大的表多一列"拍"。"""
    spans = ["0:01..0:02", "0:02..0:03"]
    assert main(["audio", str(plain_mp4), *spans, "--grid", "120@0:00.25"]) == 0
    out = capsys.readouterr().out
    assert "拍网格：120 BPM，第 0 拍 0:00.25。" in out
    audio = only_video(vidoc_home) / "audio"
    marked = [beat_cells((audio / f"{stem}_g120-250.md").read_text("utf-8"))
              for stem in ("r00001000-00002000", "r00002000-00003000")]  # fmt: skip
    assert [{t: b for t, b in cells.items() if b} for cells in marked] == [
        {"0:01.24": "2", "0:01.74": "3"},
        {"0:02.24": "4", "0:02.74": "5"},
    ]


@pytest.mark.parametrize(
    ("args", "said"),
    [(["--grid", "120@0:00.25"], "写上要放大的时间段"),
     (["0:01..0:02", "--grid", "120"], "看不懂")],
)  # fmt: skip
def test_a_grid_written_wrong_stops_before_any_work(
    plain_mp4: Path,
    vidoc_home: Path,
    capsys: pytest.CaptureFixture[str],
    args: list[str],
    said: str,
) -> None:
    assert main(["audio", str(plain_mp4), *args]) == 2
    assert said in capsys.readouterr().err
    assert not (vidoc_home / "videos").exists()


def test_bad_spans_stop_before_any_work(
    plain_mp4: Path, vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["audio", str(plain_mp4), "0:02..0:01"]) == 2
    assert "起点要早于终点" in capsys.readouterr().err
    assert not (vidoc_home / "videos").exists()  # 写法不对，视频都不用处理


def test_spans_past_the_end_produce_nothing(
    plain_mp4: Path, vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["audio", str(plain_mp4), "0:01..0:02", "0:02..0:09"]) == 2
    assert "超过视频时长 0:03.00" in capsys.readouterr().err
    assert not (only_video(vidoc_home) / "audio").exists()


@pytest.fixture
def song_mp3(make_video: MakeVideo) -> Path:
    """3 秒的 MP3，带封面（FFmpeg 里是一条标着 attached_pic 的视频流），
    1 秒处一下 10 毫秒的咔嗒。"""
    cover = make_video("cover.png", "-f", "lavfi", "-i", "color=c=red:s=64x64", "-frames:v", "1")
    return make_video(
        "song.mp3",
        "-f", "lavfi", "-i", "aevalsrc=0.9*between(t\\,1\\,1.01)*sin(2*PI*1000*t):s=44100:d=3",
        "-i", str(cover), "-map", "0:a", "-map", "1:v", "-c:a", "libmp3lame", "-b:a", "128k",
        "-c:v", "mjpeg", "-disposition:v:0", "attached_pic", "-id3v2_version", "3",
    )  # fmt: skip


def test_an_audio_file_is_heard_on_its_own_clock(
    song_mp3: Path, vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """配乐、音乐直接看声音：0:00 是音轨的起点（MP3 编码器垫在开头的那段不算），
    1 秒的咔嗒落在 0:01.00。"""
    assert main(["audio", str(song_mp3)]) == 0
    work = only_video(vidoc_home)
    out = capsys.readouterr().out
    assert re.search(
        r"^原文件：MP2/3 \(MPEG audio layer 2/3\) · mp3 · 44\.1 kHz 单声道 · 128 kbps · 0\.\d MB$",
        out,
        re.MULTILINE,
    ), out
    assert "（22050 Hz 单声道，0:03.00）" in out
    assert re.search(r"^最响：0:01\.0[01]，", out, re.MULTILINE), out
    assert "\n画面：没有（音频文件）\n" in out
    table = (work / "audio" / "m0000.md").read_text(encoding="utf-8")
    assert "画面：没有（音频文件）" in table and "画面变化" not in table
    with wave.open(str(work / "audio" / "track.wav")) as w:
        assert w.getnframes() == 3 * 22050


def test_info_on_an_audio_file_says_it_has_no_picture(
    song_mp3: Path, vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["info", str(song_mp3)]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert re.fullmatch(r"0:03\.\d+ · 没有画面（音频文件）", lines[1]), lines
    assert lines[2].startswith("文件：MP2/3 (MPEG audio layer 2/3) · ")
    assert not any(line.startswith("画面：") for line in lines)


def test_commands_that_need_a_picture_point_an_audio_file_to_vidoc_audio(
    song_mp3: Path, vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """音频文件没有画面可拆：browse、frame 停下（退出码 2），指向 vidoc audio，不留下产物目录。"""
    for command in (["browse", str(song_mp3)], ["frame", str(song_mp3), "0:01"]):
        assert main(command) == 2
        err = capsys.readouterr().err
        assert "没有画面" in err and "vidoc audio" in err, err
        assert not (vidoc_home / "videos").exists() or not any((vidoc_home / "videos").iterdir())
    # 先看过声音的，取材的结果留着给 vidoc audio 用
    assert main(["audio", str(song_mp3)]) == 0
    assert main(["browse", str(song_mp3)]) == 2
    assert (only_video(vidoc_home) / "audio" / "track.wav").exists()
    capsys.readouterr()
    assert main(["list"]) == 0
    out = capsys.readouterr().out
    assert f"音频文件：看声音用 vidoc audio {song_mp3}" in out, out
    assert "未完成" not in out


def test_video_without_audio_says_so(
    silent_mp4: Path, vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["audio", str(silent_mp4), "--speech"]) == 0
    assert "这个视频没有音轨" in capsys.readouterr().out
    assert not (only_video(vidoc_home) / "audio").exists()


def test_model_unavailable_stops_with_code_4_and_keeps_the_track(
    plain_mp4: Path,
    vidoc_home: Path,
    fake_whisper: FakeWhisper,
    capsys: pytest.CaptureFixture[str],
) -> None:
    fake_whisper.unavailable = "下载转写模型失败：网络不通"
    assert main(["audio", str(plain_mp4), "--speech"]) == 4
    assert "下载转写模型失败：网络不通" in capsys.readouterr().err
    audio = only_video(vidoc_home) / "audio"
    assert (audio / "track.wav").exists() and not (audio / "m0000.md").exists()

    fake_whisper.unavailable = None
    assert main(["audio", str(plain_mp4), "--speech"]) == 0
    assert "[1] 0:00.00..0:01.00 hello from the fake whisper" in (audio / "m0000.md").read_text(
        encoding="utf-8"
    )


def test_speech_can_go_to_the_cloud_engine(
    plain_mp4: Path,
    vidoc_home: Path,
    fake_whisper: FakeWhisper,
    fake_doubao: FakeDoubao,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """两个引擎都能用：--engine doubao 把音轨传到豆包语音转写，结果和本地的一样记下、叠上图表。"""
    put_key(vidoc_home / "keys")
    assert main(["audio", str(plain_mp4), "--speech", "--engine", "doubao"]) == 0
    out = capsys.readouterr().out
    assert f"转写：1 句（{doubao.NAME}）" in out
    assert fake_whisper.recognized == 0 and len(fake_doubao.submitted) == 1
    assert fake_doubao.heard_seconds() == pytest.approx(3, abs=0.1)
    audio = only_video(vidoc_home) / "audio"
    assert "[1] 0:00.10..0:00.90 hello from the fake doubao" in (audio / "speech.md").read_text(
        encoding="utf-8"
    )
    assert main(["audio", str(plain_mp4)]) == 0  # 不加 --speech 也带着，不再上传
    assert len(fake_doubao.submitted) == 1


def test_changing_the_engine_transcribes_again(
    plain_mp4: Path,
    vidoc_home: Path,
    fake_whisper: FakeWhisper,
    fake_doubao: FakeDoubao,
) -> None:
    """换了引擎或语言就重新转写；同样的再跑一次跳过。"""
    put_key(vidoc_home / "keys")
    assert main(["audio", str(plain_mp4), "--speech"]) == 0
    assert main(["audio", str(plain_mp4), "--speech"]) == 0
    assert fake_whisper.recognized == 1
    assert main(["audio", str(plain_mp4), "--speech", "--engine", "doubao"]) == 0
    assert main(["audio", str(plain_mp4), "--speech", "--engine", "doubao"]) == 0
    assert len(fake_doubao.submitted) == 1
    assert (
        main(["audio", str(plain_mp4), "--speech", "--engine", "doubao", "--language", "ko"]) == 0
    )
    assert len(fake_doubao.submitted) == 2
    said = (only_video(vidoc_home) / ".state" / "speech.json").read_text(encoding="utf-8")
    assert doubao.NAME in said and '"ko"' in said


def test_a_language_given_reaches_the_engine(
    plain_mp4: Path,
    vidoc_home: Path,
    fake_whisper: FakeWhisper,
    fake_doubao: FakeDoubao,
    capsys: pytest.CaptureFixture[str],
) -> None:
    put_key(vidoc_home / "keys")
    assert main(["audio", str(plain_mp4), "--speech", "--language", "ko"]) == 0
    assert fake_whisper.languages_asked == ["ko"]
    assert "语言 ko）" in capsys.readouterr().out
    assert main(["audio", str(plain_mp4), "0:01..0:02", "--speech", "--engine", "doubao",
                 "--language", "ko"]) == 0  # fmt: skip
    assert fake_doubao.submitted[0]["audio"]["language"] == "ko-KR"


def test_a_span_goes_to_the_cloud_on_its_own(
    plain_mp4: Path,
    vidoc_home: Path,
    fake_doubao: FakeDoubao,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """单独转写一段也能用云端：只传这一段，时间加回全片，不写 speech.json。"""
    put_key(vidoc_home / "keys")
    fake_doubao.utterances = [{"start_time": 200, "end_time": 700, "text": "sung bit"}]
    assert main(["audio", str(plain_mp4), "0:01..0:02", "--speech", "--engine", "doubao"]) == 0
    assert fake_doubao.heard_seconds() == pytest.approx(1, abs=0.1)
    work = only_video(vidoc_home)
    assert not (work / ".state" / "speech.json").exists()
    table = (work / "audio" / "r00001000-00002000_s1000.md").read_text(encoding="utf-8")
    assert "[1] 0:01.20..0:01.70 sung bit" in table
    assert f"这一段从 0:01.00 起单独转写，1 句（{doubao.NAME}）" in capsys.readouterr().out


def test_engine_and_language_need_speech(
    plain_mp4: Path, vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    for extra in (["--engine", "doubao"], ["--language", "ko"]):
        assert main(["audio", str(plain_mp4), *extra]) == 2
        assert "--speech" in capsys.readouterr().err
    assert not vidoc_home.exists(), "写法不对，什么都没做"


def test_a_language_the_engine_does_not_know_stops_before_any_work(
    plain_mp4: Path, vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["audio", str(plain_mp4), "--speech", "--language", "xx"]) == 2
    err = capsys.readouterr().err
    assert "whisper" in err and "xx" in err and "ko" in err
    # whisper 认斯瓦希里语，豆包不认：按选的引擎核对
    assert (
        main(["audio", str(plain_mp4), "--speech", "--engine", "doubao", "--language", "sw"]) == 2
    )
    err = capsys.readouterr().err
    assert "doubao" in err and "ko" in err
    assert not vidoc_home.exists(), "写法不对，什么都没做"


def test_cloud_engine_without_a_key_stops_before_any_work(
    plain_mp4: Path,
    vidoc_home: Path,
    fake_doubao: FakeDoubao,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """密钥在动手之前从设置层取：没放好就停下（退出码 4），什么都没导出、什么都没上传。"""
    assert main(["audio", str(plain_mp4), "--speech", "--engine", "doubao"]) == 4
    assert str(vidoc_home / "keys" / "doubao.env") in capsys.readouterr().err
    assert fake_doubao.requests == []
    assert not (vidoc_home / "videos").exists()
    put_key(vidoc_home / "keys")
    assert main(["audio", str(plain_mp4), "--speech", "--engine", "doubao"]) == 0


def test_defaults_come_from_the_settings_file(
    plain_mp4: Path,
    vidoc_home: Path,
    fake_whisper: FakeWhisper,
    fake_doubao: FakeDoubao,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """没写 --engine、--language 用 config.toml 的默认值；命令里写了的为准。"""
    put_key(vidoc_home / "keys")
    (vidoc_home / "config.toml").write_text(
        '[speech]\nengine = "doubao"\nlanguage = "ko"\n', encoding="utf-8"
    )
    assert main(["audio", str(plain_mp4), "--speech"]) == 0
    assert fake_doubao.submitted[0]["audio"]["language"] == "ko-KR"
    assert main(["audio", str(plain_mp4), "--speech", "--engine", "whisper"]) == 0
    assert fake_whisper.languages_asked == ["ko"]
    assert len(fake_doubao.submitted) == 1


@pytest.mark.parametrize(
    ("settings", "said"),
    [
        ('[speech]\nengine = "qwen"\n', "qwen 不是能用的引擎"),
        ('[speech]\nlanguage = "xx"\n', "speech.language"),
        ('[speech]\nengin = "doubao"\n', "speech.engin 不认识"),
    ],
)
def test_settings_written_wrong_stop_before_any_work(
    plain_mp4: Path,
    vidoc_home: Path,
    capsys: pytest.CaptureFixture[str],
    settings: str,
    said: str,
) -> None:
    vidoc_home.mkdir()
    (vidoc_home / "config.toml").write_text(settings, encoding="utf-8")
    assert main(["audio", str(plain_mp4), "--speech"]) == 2
    err = capsys.readouterr().err
    assert said in err and str(vidoc_home / "config.toml") in err
    assert not (vidoc_home / "videos").exists()
