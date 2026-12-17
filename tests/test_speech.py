"""端到端：vidoc speech 按需转写人声。整片的转写叠进声音图表，只听一段的另存一份；引擎、语言、
设置层的默认值和密钥都在动手之前核对。

识别用 conftest 的 FakeWhisper（不联网、不下模型）和 FakeDoubao（本机的假服务，不连真服务）；
真模型的识别见 tests/split/speech/test_whisper_real.py。
"""

import json
import shutil
from pathlib import Path

import pytest

from tests.conftest import FakeDoubao, FakeWhisper, only_video, put_key
from vidoc import pipeline
from vidoc.cli import main
from vidoc.split.sound import contract as sound_contract
from vidoc.split.speech.contract import SpeechUnavailable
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
    assert "\n视频：0:03.00 · 320×240 横屏 · 30 帧/秒 · 音轨 1 条 · 没有内嵌字幕\n" in out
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


def test_the_cloud_engine_hears_the_track_at_its_own_sample_rate(
    plain_mp4: Path, vidoc_home: Path, fake_doubao: FakeDoubao
) -> None:
    """豆包听的是音轨原样的采样率，不降到 whisper 要的 16 kHz：同一段 rap 降到 16 kHz 转出 0 句，
    原样的 22.05 kHz 转出 7 句（实测见架构文档第 5 节）。"""
    put_key(vidoc_home / "keys")
    assert main(["speech", str(plain_mp4), "0:01..0:02", "--engine", "doubao"]) == 0
    assert fake_doubao.heard_rate() == sound_contract.RATE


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
    """换了模型（引擎的名字变了）、交给引擎的音频变了、存下的格式是旧的，就重转、原地覆盖；vidoc
    升级不算。"""
    assert main(["speech", str(plain_mp4)]) == 0
    monkeypatch.setattr(pipeline, "code_fingerprint", lambda: "vidoc 更新过")
    assert main(["speech", str(plain_mp4)]) == 0
    assert fake_whisper.recognized == 1
    monkeypatch.setattr(whisper_cpp, "NAME", "whisper.cpp 换过的模型")
    assert main(["speech", str(plain_mp4)]) == 0
    assert fake_whisper.recognized == 2
    monkeypatch.setattr(whisper_cpp, "AUDIO", "24 kHz 单声道")
    assert main(["speech", str(plain_mp4)]) == 0
    assert fake_whisper.recognized == 3
    archive = only_video(vidoc_home) / ".state" / "speech" / "whisper.json"
    archive.write_text(json.dumps({"version": 0}), encoding="utf-8")
    assert main(["speech", str(plain_mp4)]) == 0
    assert fake_whisper.recognized == 4
    assert json.loads(archive.read_text(encoding="utf-8"))["version"] == 1


def test_archives_made_before_the_audio_was_recorded(
    plain_mp4: Path,
    vidoc_home: Path,
    fake_whisper: FakeWhisper,
    fake_doubao: FakeDoubao,
) -> None:
    """存档不记交给引擎的音频时，各引擎收的都是 16 kHz 单声道：whisper 现在也是，照样沿用；豆包现在
    听音轨原样的采样率，那时的转写重转、覆盖（第七轮复测：16 kHz 转不出 promo-3 的 rap）。"""
    put_key(vidoc_home / "keys")
    assert main(["speech", str(plain_mp4)]) == 0
    assert main(["speech", str(plain_mp4), "--engine", "doubao"]) == 0
    archives = only_video(vidoc_home) / ".state" / "speech"
    for archive in archives.glob("*.json"):
        speech = json.loads(archive.read_text(encoding="utf-8"))
        del speech["audio"]
        archive.write_text(json.dumps(speech), encoding="utf-8")
    assert main(["speech", str(plain_mp4)]) == 0
    assert main(["speech", str(plain_mp4), "--engine", "doubao"]) == 0
    assert (fake_whisper.recognized, len(fake_doubao.submitted)) == (1, 2)
    redone = json.loads((archives / "doubao.json").read_text(encoding="utf-8"))
    assert redone["audio"] == doubao.AUDIO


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


def test_the_old_audio_speech_is_gone(
    plain_mp4: Path,
    vidoc_home: Path,
    fake_whisper: FakeWhisper,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """旧写法 audio --speech 弃用过一个版本后去掉：转写只有 vidoc speech 一个入口。audio 不认
    --speech、--engine、--language，按不认识的参数停下，什么都不识别、不建目录。"""
    with pytest.raises(SystemExit) as stop:
        main(["audio", "--help"])
    assert stop.value.code == 0
    assert "--speech" not in (shown := capsys.readouterr().out) and "--engine" not in shown
    for extra in (["--speech"], ["--engine", "whisper"], ["--language", "ko"]):
        with pytest.raises(SystemExit) as stop:
            main(["audio", str(plain_mp4), *extra])
        assert stop.value.code == 2
    assert fake_whisper.recognized == 0
    assert not vidoc_home.exists(), "写法不对，什么都没做"


def test_the_same_span_written_twice_is_heard_once(
    plain_mp4: Path,
    vidoc_home: Path,
    fake_whisper: FakeWhisper,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """一条命令里同一段写了两遍（写法可以不同）：只识别一次，两种写法各有一行结果。"""
    assert main(["speech", str(plain_mp4), "0:01..0:02", "0:01.0..0:02.00"]) == 0
    assert fake_whisper.recognized == 1
    first, second = capsys.readouterr().out.splitlines()[:2]
    assert first.startswith("0:01..0:02 → ") and second.startswith("0:01.0..0:02.00 → ")


def test_spans_heard_before_a_failure_are_written_out(
    plain_mp4: Path,
    vidoc_home: Path,
    fake_whisper: FakeWhisper,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """几段里中途失败：之前听完的那几段全文已经写出，地图列出的都在；重跑只补没听完的。"""
    heard = whisper_cpp.transcribe

    def once(*args):  # type: ignore[no-untyped-def]
        if fake_whisper.recognized:
            raise SpeechUnavailable("识别失败：网络不通")
        return heard(*args)

    monkeypatch.setattr(whisper_cpp, "transcribe", once)
    assert main(["speech", str(plain_mp4), "0:00..0:01", "0:01..0:02"]) == 4
    work = only_video(vidoc_home)
    assert (work / "speech" / "whisper-r00000000-00001000.md").exists()
    assert main(["info", str(plain_mp4)]) == 0
    readme = (work / "README.md").read_text(encoding="utf-8")
    listed = [
        part.split("`")[1] for part in readme.split("\n- 转写：")[1].split("\n")[0].split("；")
    ]
    assert listed and all((work / file).exists() for file in listed), listed
    monkeypatch.setattr(whisper_cpp, "transcribe", heard)
    assert main(["speech", str(plain_mp4), "0:00..0:01", "0:01..0:02"]) == 0
    assert fake_whisper.recognized == 2


@pytest.mark.parametrize(
    ("impl", "asked", "key", "redone"),
    [
        # 旧版交给豆包的是 16 kHz：收进存档、列在地图上，同样的请求重转
        (f"{doubao.NAME} language=ko", ["--engine", "doubao", "--language", "ko"], "doubao-ko",
         (1, 0)),
        (f"{whisper_cpp.NAME} language=引擎自定", [], "whisper", (0, 0)),
        # 还没有 --language 的版本，戳里只有模型
        (whisper_cpp.NAME, [], "whisper", (0, 0)),
    ],
)  # fmt: skip
def test_a_whole_transcript_left_by_an_older_vidoc_is_adopted_for_the_same_request(
    plain_mp4: Path,
    vidoc_home: Path,
    fake_whisper: FakeWhisper,
    fake_doubao: FakeDoubao,
    capsys: pytest.CaptureFixture[str],
    impl: str,
    asked: list[str],
    key: str,
    redone: tuple[int, int],
) -> None:
    """旧版只留下叠在声音图表上的 speech.json、没有存档：每条命令按当时的请求（记在它的增量戳里）
    存一份、写出全文。同样的请求照沿用的规矩：whisper 当时收的音频和现在一样，沿用，不再识别；豆包
    当时收的是 16 kHz，重转。"""
    put_key(vidoc_home / "keys")
    assert main(["speech", str(plain_mp4), *asked]) == 0
    work = only_video(vidoc_home)
    # 退回旧版留下的样子：只有 speech.json 和转写那一步的增量戳，句子里不记交给引擎的音频
    shutil.rmtree(work / ".state" / "speech")
    shutil.rmtree(work / "speech")
    whole = work / ".state" / "speech.json"
    speech = json.loads(whole.read_text(encoding="utf-8"))
    del speech["audio"]
    whole.write_text(json.dumps(speech), encoding="utf-8")
    stamp = {"inputs": {}, "impl": impl, "code": "旧版 vidoc"}
    (work / ".state" / "stamps" / "speech.json").write_text(json.dumps(stamp), encoding="utf-8")
    assert main(["info", str(plain_mp4)]) == 0
    assert (work / "speech" / f"{key}.md").exists()
    sent, recognized = len(fake_doubao.submitted), fake_whisper.recognized
    capsys.readouterr()
    assert main(["speech", str(plain_mp4), *asked]) == 0
    kept = "沿用之前同样的转写，没有重新识别" in capsys.readouterr().out
    assert (len(fake_doubao.submitted) - sent, fake_whisper.recognized - recognized) == redone
    assert kept == (redone == (0, 0))


def test_a_whole_transcript_without_its_request_is_listed_but_not_reused(
    plain_mp4: Path,
    vidoc_home: Path,
    fake_whisper: FakeWhisper,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """旧版的 speech.json 没有增量戳，不知道当时按什么语言听的：地图照样列出，同样的请求
    重新识别。"""
    assert main(["speech", str(plain_mp4)]) == 0
    work = only_video(vidoc_home)
    shutil.rmtree(work / ".state" / "speech")
    shutil.rmtree(work / "speech")
    capsys.readouterr()
    assert main(["info", str(plain_mp4)]) == 0
    assert "已有：基本信息、转写 1 份" in capsys.readouterr().out.splitlines()
    readme = (work / "README.md").read_text(encoding="utf-8")
    assert "\n- 转写：整片，whisper.cpp " in readme and "旧版留下的，没有单独的全文" in readme
    assert main(["speech", str(plain_mp4)]) == 0
    assert fake_whisper.recognized == 2


def test_the_map_names_the_transcript_the_charts_were_drawn_with(
    plain_mp4: Path, vidoc_home: Path
) -> None:
    """地图说声音图表叠了哪份转写，按画图时实际叠上的：图表之后才转写的，等 vidoc audio
    重画才算。"""
    assert main(["audio", str(plain_mp4)]) == 0
    assert main(["speech", str(plain_mp4)]) == 0
    readme = only_video(vidoc_home) / "README.md"
    assert "声音图表叠的转写" not in readme.read_text(encoding="utf-8")
    assert main(["audio", str(plain_mp4)]) == 0
    assert "\n- 声音图表叠的转写：`speech/whisper.md`\n" in readme.read_text(encoding="utf-8")


def test_a_transcript_record_from_an_older_vidoc_does_not_stop_the_charts(
    plain_mp4: Path, vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """转写的记录格式旧了（叠在图表上的和存下的同一个契约，一起旧）：图表照画、不叠它；地图、info
    都说转写是读不了的旧版记录，不算已有，也不算还没有，同样的请求再跑时重转。"""
    assert main(["speech", str(plain_mp4)]) == 0
    work = only_video(vidoc_home)
    for record in (work / ".state" / "speech.json", work / ".state" / "speech" / "whisper.json"):
        record.write_text(json.dumps({"version": 0}), encoding="utf-8")
    capsys.readouterr()
    assert main(["audio", str(plain_mp4)]) == 0
    out = capsys.readouterr().out
    assert "hello" not in (work / "audio" / "m0000.md").read_text(encoding="utf-8")
    assert "还没有：转写" not in out
    readme = (work / "README.md").read_text(encoding="utf-8")
    assert "声音图表叠的转写" not in readme and "- 转写：" not in readme.split("## 读不了")[0]
    remade = "vidoc speech 同样的请求再跑一次时重转"
    assert f"\n## 读不了的旧版记录\n\n- 转写：`speech/whisper.md`（{remade}）\n" in readme
    assert main(["info", str(plain_mp4)]) == 0
    out = capsys.readouterr().out
    assert f"\n读不了的旧版记录：转写（{remade}）\n" in out and "转写 1 份" not in out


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
