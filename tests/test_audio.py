"""端到端：vidoc audio 按需看声音。browse 不碰声音；音轨、每分钟的图和表、放大的一段，都在
同一条时间轴上。转写（vidoc speech）见 test_speech.py。
"""

import os
import re
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
import pytest

from tests.conftest import FakeWhisper, MakeVideo, beat_cells, only_video
from vidoc.cli import main
from vidoc.watch.audio.impl import bands


def test_browse_leaves_sound_alone(
    plain_mp4: Path, vidoc_home: Path, fake_whisper: FakeWhisper
) -> None:
    assert main(["browse", str(plain_mp4)]) == 0
    work = only_video(vidoc_home)
    assert not (work / "audio").exists()
    assert fake_whisper.models_asked == 0
    readme = (work / "README.md").read_text(encoding="utf-8")
    assert "\n音轨：aac LC · 44.1 kHz 单声道 · " in readme
    # 声音按需生成：地图只在还没有的一节写哪条命令出、要多久
    assert "audio/" not in readme
    assert "\n- 声音图表 vidoc audio（不到 10 秒）：" in readme
    assert (
        "\n- 转写 vidoc speech（whisper 本地不到 10 秒 · 豆包云端不到 10 秒，音频要上传）："
        in readme
    )


def test_audio_charts_each_minute_without_browsing(
    plain_mp4: Path,
    vidoc_home: Path,
    fake_whisper: FakeWhisper,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """只看声音不必先拆画面：取材之后直接导出音轨、画图，地图写上已有的。之后再 browse，取材的
    结果共用。"""
    assert main(["audio", str(plain_mp4)]) == 0
    work = only_video(vidoc_home)
    assert not (work / "main").exists()
    assert "\n- 声音图表：每分钟一张图和一张逐秒表，共 1 分钟（`audio/m0000.png` 起，" in (
        work / "README.md"
    ).read_text(encoding="utf-8")
    audio = work / "audio"
    assert sorted(p.name for p in audio.iterdir()) == ["m0000.md", "m0000.png", "track.wav"]
    out = capsys.readouterr().out
    assert f"音轨：{audio / 'track.wav'}（22050 Hz 单声道，0:03.00）" in out
    assert f"声音图和逐秒表：{audio / 'm0000.png'}、m0000.md 起，共 1 分钟" in out
    assert re.search(r"^最响：0:0\d\.\d\d，-?\d+ dB$", out, re.MULTILINE), out
    loudness = r"^整体响度（EBU R128）：-\d+\.\d LUFS，响度范围 \d+\.\d LU，真峰值 -\d+\.\d dBTP$"
    assert re.search(loudness, out, re.MULTILINE), out
    assert "\n全片节拍候选：不到 10 秒，不估。\n" in out
    assert "转写：" not in out and "画面变化：" not in out  # 叠不上的写在末尾那一块里
    assert fake_whisper.models_asked == 0
    table = (audio / "m0000.md").read_text(encoding="utf-8")
    assert table.startswith("# 第 0 分钟的声音（0:00–0:02）\n")
    assert main(["browse", str(plain_mp4)]) == 0
    assert (work / "README.md").exists() and (audio / "m0000.md").exists()
    # 取过帧，再看声音时画面变化叠进图表：取帧的结果是声音图表的输入，变了就重画
    capsys.readouterr()
    assert main(["audio", str(plain_mp4)]) == 0
    out = capsys.readouterr().out
    assert "\n画面变化：已叠进图表（每帧新增的信息，字节）\n" in out
    # 只剩转写能让表更丰富：状态一行，写代价和多出什么
    assert out.endswith(
        "\n还没有：转写 vidoc speech（whisper 本地不到 10 秒 · 豆包云端不到 10 秒，音频要上传），"
        "表里会多出句子\n"
    )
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
    zooms = lines.index(next(line for line in lines if line.startswith("0:01..0:02 → ")))
    assert lines[zooms : zooms + 2] == [
        f"0:01..0:02 → 0:01.00..0:02.00，每行 0.02 秒  "
        f"{audio / 'r00001000-00002000.png'}  {audio / 'r00001000-00002000.md'}",
        f"0:00.5..0:01 → 0:00.50..0:01.00，每行 0.01 秒  "
        f"{audio / 'r00000500-00001000.png'}  {audio / 'r00000500-00001000.md'}",
    ]


def test_a_zoom_is_returned_as_is_until_what_it_shows_changes(
    plain_mp4: Path, vidoc_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """写法不同、对齐后一样的一段是同一个文件，直接返回，不再算；整片转写过，放大的也叠上句子。"""
    measured: list[object] = []
    measure = bands.measure

    def counting(track, window):  # type: ignore[no-untyped-def]
        measured.append(window)
        return measure(track, window)

    monkeypatch.setattr(bands, "measure", counting)
    assert main(["audio", str(plain_mp4), "0:01..0:02"]) == 0
    done = len(measured)
    assert main(["audio", str(plain_mp4), "0:01.0..0:02.00"]) == 0
    assert len(measured) == done
    assert main(["speech", str(plain_mp4)]) == 0
    assert main(["audio", str(plain_mp4), "0:01..0:02"]) == 0
    assert len(measured) > done, "叠的转写变了，重画"
    table = only_video(vidoc_home) / "audio" / "r00001000-00002000.md"
    assert "全片 1 句" in table.read_text(encoding="utf-8")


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


def test_commands_that_need_a_picture_name_what_an_audio_file_can_use(
    song_mp3: Path, vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """音频文件没有画面可拆：browse、frame 停下（退出码 2），写明能用哪几条，不留下产物目录。"""
    for command in (["browse", str(song_mp3)], ["frame", str(song_mp3), "0:01"]):
        assert main(command) == 2
        err = capsys.readouterr().err
        assert "没有画面" in err and "vidoc info、vidoc audio、vidoc speech" in err, err
        assert not (vidoc_home / "videos").exists() or not any((vidoc_home / "videos").iterdir())
    # 先看过声音的，取材的结果留着给 vidoc audio 用
    assert main(["audio", str(song_mp3)]) == 0
    assert "\n新文件：0:03.00 · 没有画面（音频文件） · 音轨 1 条 · " in capsys.readouterr().out
    assert main(["browse", str(song_mp3)]) == 2
    assert (only_video(vidoc_home) / "audio" / "track.wav").exists()
    capsys.readouterr()
    assert main(["list"]) == 0
    out = capsys.readouterr().out
    assert f"原文件：{song_mp3}\n  0:03.00 · 已有：基本信息、声音图表 · 占用 " in out, out
    assert "未完成" not in out


def test_video_without_audio_says_so(
    silent_mp4: Path, vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["audio", str(silent_mp4)]) == 0
    assert "这个视频没有音轨" in capsys.readouterr().out
    assert not (only_video(vidoc_home) / "audio").exists()
