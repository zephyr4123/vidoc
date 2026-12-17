"""端到端：vidoc speech 按需转写人声。整片的转写叠进声音图表，只听一段的另存一份；引擎、语言、
设置层的默认值和密钥都在动手之前核对。

识别用 conftest 的 FakeWhisper（不联网、不下模型）和 FakeDoubao（本机的假服务，不连真服务）；
真模型的识别见 tests/split/speech/test_whisper_real.py。
"""

import json
from pathlib import Path

import pytest

from tests.conftest import FakeDoubao, FakeWhisper, only_video, put_key
from vidoc import pipeline
from vidoc.cli import main
from vidoc.split.speech.core import Line
from vidoc.split.speech.impl import doubao, whisper_cpp

WHISPER = whisper_cpp.NAME


def _in_use(work: Path) -> dict:  # type: ignore[type-arg]
    """叠进声音图表的那一份：最近一次整片转写。"""
    data: dict = json.loads((work / ".state" / "speech.json").read_text(encoding="utf-8"))  # type: ignore[type-arg]
    return data


def test_speech_writes_the_transcript_and_the_charts_carry_it(
    plain_mp4: Path,
    vidoc_home: Path,
    fake_whisper: FakeWhisper,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """转写整片：全文一句一行；之后看声音，图表叠着它，不再识别，也不必先画图表。"""
    fake_whisper.language = "zh"
    fake_whisper.lines = [Line(200, 1_400, "第一句"), Line(1_500, 2_600, "第二句")]
    assert main(["speech", str(plain_mp4)]) == 0
    work = only_video(vidoc_home)
    said = work / "speech" / "whisper.md"
    out = capsys.readouterr().out
    assert out.startswith(f"整片 → 转写：2 句（{WHISPER}，语言 zh）  {said}\n用时 ")
    # 第一次碰这个视频：全部层的有没有和代价，不叫它先跑哪个
    assert "\n新视频：0:03.00 · 320×240 横屏 · 30 帧/秒 · 音轨 1 条 · 没有内嵌字幕\n" in out
    assert "\n  已有：基本信息、转写 1 份\n" in out
    text = said.read_text(encoding="utf-8")
    assert text.startswith(f"# 转写\n\n转写：2 句（{WHISPER}，语言 zh）。\n")
    assert "[1] 0:00.20..0:01.40 第一句\n[2] 0:01.50..0:02.60 第二句\n" in text
    assert not (work / "audio" / "m0000.md").exists()  # 只转写，不画图表

    assert main(["audio", str(plain_mp4)]) == 0
    assert f"转写：2 句（{WHISPER}，语言 zh）" in capsys.readouterr().out
    table = (work / "audio" / "m0000.md").read_text(encoding="utf-8")
    assert "[1] 0:00.20..0:01.40 第一句" in table and "[2] 0:01.50..0:02.60 第二句" in table
    assert fake_whisper.recognized == 1


def test_the_charts_keep_the_transcript_without_the_model(
    plain_mp4: Path,
    vidoc_home: Path,
    fake_whisper: FakeWhisper,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """转写过的视频，vidoc 更新以后看声音、再要同样的转写都不重新识别：旧的句子照样叠在图上，
    模型不在（如断网）也照常出图。"""
    assert main(["speech", str(plain_mp4)]) == 0
    monkeypatch.setattr(pipeline, "code_fingerprint", lambda: "vidoc 更新过")
    fake_whisper.unavailable = "下载转写模型失败：网络不通"
    assert main(["audio", str(plain_mp4)]) == 0
    table = (only_video(vidoc_home) / "audio" / "m0000.md").read_text(encoding="utf-8")
    assert "hello from the fake whisper" in table
    assert main(["speech", str(plain_mp4)]) == 0
    assert fake_whisper.recognized == 1


def test_spans_are_heard_on_their_own_and_leave_the_charts_alone(
    plain_mp4: Path,
    vidoc_home: Path,
    fake_whisper: FakeWhisper,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """写了时间段就只听这几段，各自从写的那一刻开始听（不按行距对齐）：句子的时间仍是全片的，
    在这一段里从 1 编号；另存一份全文，整片的转写和声音图表不变。"""
    assert main(["speech", str(plain_mp4)]) == 0
    capsys.readouterr()
    fake_whisper.lines = [Line(300, 900, "sung bit")]
    assert main(["speech", str(plain_mp4), "0:01.03..0:02"]) == 0
    work = only_video(vidoc_home)
    assert fake_whisper.heard_samples[-1] == (2_000 - 1_030) * 16
    said = work / "speech" / "whisper-r00001030-00002000.md"
    assert capsys.readouterr().out.startswith(
        f"0:01.03..0:02 → 转写：1 句（{WHISPER}，语言 en）  {said}\n用时 "
    )
    text = said.read_text(encoding="utf-8")
    assert text.startswith("# 转写 0:01.03..0:02.00（从 0:01.03 起听）\n")
    assert "[1] 0:01.33..0:01.93 sung bit" in text
    assert "hello from the fake whisper" in (work / "speech" / "whisper.md").read_text("utf-8")
    assert _in_use(work)["sentences"][0]["text"] == "hello from the fake whisper"


def test_spans_are_named_by_the_time_they_mean(plain_mp4: Path, vidoc_home: Path) -> None:
    """名字由引擎、语言和时间段的毫秒数定：写法不同、意思一样是同一份；起点只差 10 毫秒也各存一份，
    从哪开始听，结果就可能不一样。"""
    spans = ["0:01..0:02", "0:01.0..0:02.00", "0:01.01..0:02"]
    assert main(["speech", str(plain_mp4), *spans, "--language", "ko"]) == 0
    names = sorted(p.name for p in (only_video(vidoc_home) / "speech").iterdir())
    assert names == ["whisper-ko-r00001000-00002000.md", "whisper-ko-r00001010-00002000.md"]


def test_a_failed_transcription_keeps_the_track_and_stops_with_code_4(
    plain_mp4: Path,
    vidoc_home: Path,
    fake_whisper: FakeWhisper,
    capsys: pytest.CaptureFixture[str],
) -> None:
    fake_whisper.unavailable = "下载转写模型失败：网络不通"
    for args in ([], ["0:01..0:02"]):
        assert main(["speech", str(plain_mp4), *args]) == 4
        assert "下载转写模型失败：网络不通" in capsys.readouterr().err
    work = only_video(vidoc_home)
    assert (work / "audio" / "track.wav").exists() and not (work / "speech").exists()

    fake_whisper.unavailable = None
    assert main(["speech", str(plain_mp4)]) == 0
    assert (work / "speech" / "whisper.md").exists()


def test_a_video_without_audio_says_so(
    silent_mp4: Path, vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["speech", str(silent_mp4)]) == 0
    assert "这个视频没有音轨" in capsys.readouterr().out
    assert not (only_video(vidoc_home) / "speech").exists()


def test_speech_can_go_to_the_cloud_engine(
    plain_mp4: Path,
    vidoc_home: Path,
    fake_whisper: FakeWhisper,
    fake_doubao: FakeDoubao,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """--engine doubao 把音轨传到豆包语音转写，输出里写明传去了哪；结果和本地的一样叠上图表。"""
    put_key(vidoc_home / "keys")
    assert main(["speech", str(plain_mp4), "--engine", "doubao"]) == 0
    out = capsys.readouterr().out
    assert f"转写：1 句（{doubao.NAME}）" in out
    assert "提醒：已把要听的音频传到豆包语音（火山引擎）识别\n" in out
    assert fake_whisper.recognized == 0 and len(fake_doubao.submitted) == 1
    assert fake_doubao.heard_seconds() == pytest.approx(3, abs=0.1)
    said = only_video(vidoc_home) / "speech" / "doubao.md"
    assert "[1] 0:00.10..0:00.90 hello from the fake doubao" in said.read_text(encoding="utf-8")
    assert main(["audio", str(plain_mp4)]) == 0  # 看声音不再上传
    assert len(fake_doubao.submitted) == 1


def test_a_local_engine_says_nothing_about_uploading(
    plain_mp4: Path, vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["speech", str(plain_mp4)]) == 0
    assert "提醒" not in capsys.readouterr().out


def test_a_span_goes_to_the_cloud_on_its_own(
    plain_mp4: Path, vidoc_home: Path, fake_doubao: FakeDoubao
) -> None:
    """只听一段也能用云端：只传这一段，时间加回全片，不动叠进图表的那一份。"""
    put_key(vidoc_home / "keys")
    fake_doubao.utterances = [{"start_time": 200, "end_time": 700, "text": "sung bit"}]
    assert main(["speech", str(plain_mp4), "0:01..0:02", "--engine", "doubao"]) == 0
    assert fake_doubao.heard_seconds() == pytest.approx(1, abs=0.1)
    work = only_video(vidoc_home)
    assert not (work / ".state" / "speech.json").exists()
    said = (work / "speech" / "doubao-r00001000-00002000.md").read_text(encoding="utf-8")
    assert "[1] 0:01.20..0:01.70 sung bit" in said


def test_the_charts_carry_the_latest_whole_transcript(
    plain_mp4: Path,
    vidoc_home: Path,
    fake_whisper: FakeWhisper,
    fake_doubao: FakeDoubao,
) -> None:
    """换引擎或语言再转整片，各自另存一份全文；叠进图表的换成最近转的那一份。"""
    put_key(vidoc_home / "keys")
    assert main(["speech", str(plain_mp4)]) == 0
    assert main(["speech", str(plain_mp4), "--engine", "doubao", "--language", "ko"]) == 0
    work = only_video(vidoc_home)
    names = sorted(p.name for p in (work / "speech").iterdir())
    assert names == ["doubao-ko.md", "whisper.md"]
    assert (_in_use(work)["engine"], _in_use(work)["language"]) == (doubao.NAME, "ko")
    assert main(["audio", str(plain_mp4)]) == 0
    table = (work / "audio" / "m0000.md").read_text(encoding="utf-8")
    assert "hello from the fake doubao" in table and "fake whisper" not in table


def test_a_language_given_reaches_the_engine(
    plain_mp4: Path,
    vidoc_home: Path,
    fake_whisper: FakeWhisper,
    fake_doubao: FakeDoubao,
    capsys: pytest.CaptureFixture[str],
) -> None:
    put_key(vidoc_home / "keys")
    assert main(["speech", str(plain_mp4), "--language", "ko"]) == 0
    assert fake_whisper.languages_asked == ["ko"]
    assert "语言 ko）" in capsys.readouterr().out
    assert (
        main(["speech", str(plain_mp4), "0:01..0:02", "--engine", "doubao", "--language", "ko"])
        == 0
    )
    assert fake_doubao.submitted[0]["audio"]["language"] == "ko-KR"


def test_a_language_the_engine_does_not_know_stops_before_any_work(
    plain_mp4: Path, vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["speech", str(plain_mp4), "--language", "xx"]) == 2
    err = capsys.readouterr().err
    assert "whisper" in err and "xx" in err and "ko" in err
    # whisper 认斯瓦希里语，豆包不认：按选的引擎核对
    assert main(["speech", str(plain_mp4), "--engine", "doubao", "--language", "sw"]) == 2
    err = capsys.readouterr().err
    assert "doubao" in err and "ko" in err
    assert not vidoc_home.exists(), "写法不对，什么都没做"


def test_bad_spans_stop_before_any_work(
    plain_mp4: Path, vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["speech", str(plain_mp4), "0:02..0:01"]) == 2
    assert "起点要早于终点" in capsys.readouterr().err
    assert not (vidoc_home / "videos").exists()


def test_cloud_engine_without_a_key_stops_before_exporting_the_track(
    plain_mp4: Path,
    vidoc_home: Path,
    fake_doubao: FakeDoubao,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """要识别时先从设置层取密钥：没放好就停下（退出码 4），音轨没导出、什么都没上传。"""
    assert main(["speech", str(plain_mp4), "--engine", "doubao"]) == 4
    assert str(vidoc_home / "keys" / "doubao.env") in capsys.readouterr().err
    assert fake_doubao.requests == []
    assert not (only_video(vidoc_home) / "audio").exists()
    put_key(vidoc_home / "keys")
    assert main(["speech", str(plain_mp4), "--engine", "doubao"]) == 0


def test_the_same_request_is_kept_and_not_sent_again(
    plain_mp4: Path,
    vidoc_home: Path,
    fake_whisper: FakeWhisper,
    fake_doubao: FakeDoubao,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """每次转写按（引擎，语言，时间段）存一份：换回原来的引擎不重传、不重计费，也不必有密钥；
    叠进图表的换回那一份。"""
    put_key(vidoc_home / "keys")
    cloud = ["speech", str(plain_mp4), "--engine", "doubao", "--language", "ko"]
    assert main(cloud) == 0
    assert main(["speech", str(plain_mp4)]) == 0
    work = only_video(vidoc_home)
    assert _in_use(work)["engine"] == whisper_cpp.NAME
    capsys.readouterr()
    (vidoc_home / "keys" / "doubao.env").unlink()
    sent = len(fake_doubao.submitted)
    assert main(cloud) == 0
    out = capsys.readouterr().out
    assert len(fake_doubao.submitted) == sent
    assert "沿用之前同样的转写，没有重新识别" in out and "提醒" not in out
    assert _in_use(work)["engine"] == doubao.NAME
    recognized = fake_whisper.recognized
    assert main(["speech", str(plain_mp4), "0:01..0:02"]) == 0
    assert main(["speech", str(plain_mp4), "0:01.0..0:02.00"]) == 0
    assert fake_whisper.recognized == recognized + 1, "同一段时间只识别一次"


def test_a_failure_keeps_what_was_transcribed_before(
    plain_mp4: Path, vidoc_home: Path, fake_whisper: FakeWhisper
) -> None:
    """识别失败不动存下的：同样的请求接着沿用，叠进图表的也还是它。"""
    assert main(["speech", str(plain_mp4)]) == 0
    work = only_video(vidoc_home)
    before = _in_use(work)
    fake_whisper.unavailable = "下载转写模型失败：网络不通"
    assert main(["speech", str(plain_mp4), "--language", "ko"]) == 4
    assert _in_use(work) == before
    assert main(["speech", str(plain_mp4)]) == 0
    assert fake_whisper.recognized == 1


def test_a_new_model_or_an_old_format_is_transcribed_again(
    plain_mp4: Path,
    vidoc_home: Path,
    fake_whisper: FakeWhisper,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """换了模型（引擎的名字变了）、存下的格式是旧的，就重转、原地覆盖；vidoc 升级不算。"""
    assert main(["speech", str(plain_mp4)]) == 0
    monkeypatch.setattr(pipeline, "code_fingerprint", lambda: "vidoc 更新过")
    assert main(["speech", str(plain_mp4)]) == 0
    assert fake_whisper.recognized == 1
    monkeypatch.setattr(whisper_cpp, "NAME", "whisper.cpp 换过的模型")
    assert main(["speech", str(plain_mp4)]) == 0
    assert fake_whisper.recognized == 2
    archive = only_video(vidoc_home) / ".state" / "speech" / "whisper.json"
    archive.write_text(json.dumps({"version": 0}), encoding="utf-8")
    assert main(["speech", str(plain_mp4)]) == 0
    assert fake_whisper.recognized == 3
    assert json.loads(archive.read_text(encoding="utf-8"))["version"] == 1


def test_defaults_come_from_the_settings_file(
    plain_mp4: Path,
    vidoc_home: Path,
    fake_whisper: FakeWhisper,
    fake_doubao: FakeDoubao,
) -> None:
    """没写 --engine、--language 用 config.toml 的默认值；命令里写了的为准。"""
    put_key(vidoc_home / "keys")
    (vidoc_home / "config.toml").write_text(
        '[speech]\nengine = "doubao"\nlanguage = "ko"\n', encoding="utf-8"
    )
    assert main(["speech", str(plain_mp4)]) == 0
    assert fake_doubao.submitted[0]["audio"]["language"] == "ko-KR"
    assert main(["speech", str(plain_mp4), "--engine", "whisper"]) == 0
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
    assert main(["speech", str(plain_mp4)]) == 2
    err = capsys.readouterr().err
    assert said in err and str(vidoc_home / "config.toml") in err
    assert not (vidoc_home / "videos").exists()


def test_the_old_audio_speech_still_works_and_says_where_it_went(
    plain_mp4: Path,
    vidoc_home: Path,
    fake_whisper: FakeWhisper,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """旧写法留一个周期：audio --speech 先转写、再看声音，提醒转写拆到了 vidoc speech。"""
    assert main(["audio", str(plain_mp4), "0:01..0:02", "--speech", "--language", "ko"]) == 0
    out = capsys.readouterr().out
    assert out.endswith("提醒：转写拆成了 vidoc speech，audio --speech 以后去掉\n")
    work = only_video(vidoc_home)
    assert (work / "speech" / "whisper-ko-r00001000-00002000.md").exists()
    assert (work / "audio" / "r00001000-00002000.md").exists()
    assert main(["audio", str(plain_mp4), "--speech"]) == 0
    assert "hello" in (work / "audio" / "m0000.md").read_text(encoding="utf-8")


def test_engine_and_language_on_audio_point_to_vidoc_speech(
    plain_mp4: Path, vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    for extra in (["--engine", "doubao"], ["--language", "ko"]):
        assert main(["audio", str(plain_mp4), *extra]) == 2
        assert "vidoc speech" in capsys.readouterr().err
    assert not vidoc_home.exists(), "写法不对，什么都没做"


def test_the_old_transcript_under_audio_is_cleared_when_the_charts_are_redrawn(
    plain_mp4: Path, vidoc_home: Path
) -> None:
    """旧版把整片的转写全文写在 audio/speech.md：重画图表时清掉，全文在 speech/ 下。"""
    assert main(["audio", str(plain_mp4)]) == 0
    old = only_video(vidoc_home) / "audio" / "speech.md"
    old.write_text("# 转写\n", encoding="utf-8")
    assert main(["speech", str(plain_mp4)]) == 0
    assert main(["audio", str(plain_mp4)]) == 0
    assert not old.exists()
