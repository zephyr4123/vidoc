"""云端引擎豆包语音：读密钥、压音频、提交、等结果、读句子。对的是本机 127.0.0.1 上的假服务（见
conftest 的 fake_doubao），不连真服务、不花钱；真服务的效果由用户用全局命令实测。"""

from pathlib import Path

import numpy as np
import pytest

from tests.conftest import FakeDoubao, put_key
from vidoc.split.speech.contract import SpeechUnavailable, Supplies
from vidoc.split.speech.impl import doubao
from vidoc.split.speech.impl.pyav_16k import SAMPLE_RATE as RATE

KEY = "test-key-123"


@pytest.fixture
def supplies(tmp_path: Path) -> Supplies:
    return Supplies(models=tmp_path / "home" / "models", keys=tmp_path / "home" / "keys")


def _tone(seconds: float) -> np.ndarray:
    t = np.arange(int(seconds * RATE)) / RATE
    return (0.3 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)


def test_sentences_come_back_with_their_times(fake_doubao: FakeDoubao, supplies: Supplies) -> None:
    put_key(supplies.keys)
    fake_doubao.utterances = [
        {"start_time": 120, "end_time": 980, "text": "第一句"},
        {"start_time": 1_200, "end_time": 2_400, "text": "第二句"},
    ]
    language, lines = doubao.recognize(_tone(3), None, supplies)
    assert language is None
    assert [(x.start_ms, x.end_ms, x.text) for x in lines] == [
        (120, 980, "第一句"),
        (1_200, 2_400, "第二句"),
    ]


def test_the_audio_goes_up_as_a_small_mp3_of_the_same_length(
    fake_doubao: FakeDoubao, supplies: Supplies
) -> None:
    """音频压成 MP3、base64 放进提交请求；时长不变，时间才对得上。"""
    put_key(supplies.keys)
    doubao.recognize(_tone(3), None, supplies)
    sent = fake_doubao.submitted[0]
    assert sent["audio"]["format"] == "mp3"
    assert fake_doubao.heard_seconds() == pytest.approx(3, abs=0.1)
    assert len(sent["audio"]["data"]) < 3 * 48_000 / 8 * 4 / 3 * 1.2  # 约 48 kbps
    assert sent["request"]["show_utterances"] is True


def test_one_task_is_submitted_then_asked_about_with_the_same_id(
    fake_doubao: FakeDoubao, supplies: Supplies
) -> None:
    put_key(supplies.keys)
    fake_doubao.busy = 3
    doubao.recognize(_tone(1), None, supplies)
    paths = [path for path, _ in fake_doubao.requests]
    assert paths[0].endswith("/submit") and all(p.endswith("/query") for p in paths[1:])
    assert fake_doubao.queries == 4, "还在排队、处理时隔一会儿再问"
    ids = {headers["X-Api-Request-Id"] for _, headers in fake_doubao.requests}
    assert len(ids) == 1
    for _, headers in fake_doubao.requests:
        assert headers["X-Api-Key"] == KEY
        assert headers["X-Api-Resource-Id"] == "volc.seedasr.auc"


def test_a_language_given_is_sent_the_way_the_service_writes_it(
    fake_doubao: FakeDoubao, supplies: Supplies
) -> None:
    """不给语言时豆包只认中英文和几种方言，韩语会被编成中英文而且不报错；给了就按它听。"""
    put_key(supplies.keys)
    language, _ = doubao.recognize(_tone(1), "ko", supplies)
    assert fake_doubao.submitted[0]["audio"]["language"] == "ko-KR"
    assert language == "ko"
    doubao.recognize(_tone(1), None, supplies)
    assert "language" not in fake_doubao.submitted[1]["audio"]


def test_silent_audio_gives_no_sentences(fake_doubao: FakeDoubao, supplies: Supplies) -> None:
    put_key(supplies.keys)
    fake_doubao.query_code = "20000003"
    assert doubao.recognize(_tone(1), None, supplies) == (None, [])


def test_a_refused_request_stops_with_the_reason_but_never_the_key(
    fake_doubao: FakeDoubao, supplies: Supplies
) -> None:
    put_key(supplies.keys)
    fake_doubao.refuse = (401, "45000030", "requested resource not granted")
    with pytest.raises(SpeechUnavailable) as stop:
        doubao.recognize(_tone(1), None, supplies)
    assert "45000030" in str(stop.value) and "not granted" in str(stop.value)
    assert KEY not in str(stop.value)


def test_a_task_that_fails_on_the_service_stops_with_its_code(
    fake_doubao: FakeDoubao, supplies: Supplies
) -> None:
    put_key(supplies.keys)
    fake_doubao.query_code = "45000151"  # 官方错误码：音频格式不正确
    with pytest.raises(SpeechUnavailable, match="45000151"):
        doubao.recognize(_tone(1), None, supplies)


def test_text_without_sentence_times_is_not_taken_as_silence(
    fake_doubao: FakeDoubao, supplies: Supplies
) -> None:
    """说转完了、有文字却没有按句的时间：读不懂就停下，不当成没人说话。"""
    put_key(supplies.keys)
    fake_doubao.utterances, fake_doubao.text = [], "有字没有时间"
    with pytest.raises(SpeechUnavailable, match="读不懂"):
        doubao.recognize(_tone(1), None, supplies)


def test_waiting_has_a_limit(
    fake_doubao: FakeDoubao, supplies: Supplies, monkeypatch: pytest.MonkeyPatch
) -> None:
    put_key(supplies.keys)
    fake_doubao.busy = 10**6
    monkeypatch.setattr(doubao, "WAIT_SECONDS", 0.0)
    with pytest.raises(SpeechUnavailable, match="等"):
        doubao.recognize(_tone(1), None, supplies)


def test_an_unreachable_service_stops_with_a_clear_reason(
    supplies: Supplies, monkeypatch: pytest.MonkeyPatch
) -> None:
    put_key(supplies.keys)
    monkeypatch.setattr(doubao, "URL", "http://127.0.0.1:9/api/v3/auc/bigmodel")
    with pytest.raises(SpeechUnavailable, match="连不上豆包语音"):
        doubao.recognize(_tone(1), None, supplies)


def test_without_a_key_file_it_says_where_to_put_one_and_sends_nothing(
    fake_doubao: FakeDoubao, supplies: Supplies, monkeypatch: pytest.MonkeyPatch
) -> None:
    """密钥只从 ~/.vidoc/keys/ 读：环境变量里有也不用。"""
    monkeypatch.setenv("VOLC_SPEECH_API_KEY", KEY)
    with pytest.raises(SpeechUnavailable) as stop:
        doubao.recognize(_tone(1), None, supplies)
    message = str(stop.value)
    assert str(supplies.keys / doubao.KEY_FILE) in message
    assert "VOLC_SPEECH_API_KEY=" in message and "600" in message
    assert fake_doubao.requests == []


def test_a_key_others_can_read_is_not_used(fake_doubao: FakeDoubao, supplies: Supplies) -> None:
    path = put_key(supplies.keys, mode=0o644)
    with pytest.raises(SpeechUnavailable, match=f"chmod 600 {path}"):
        doubao.recognize(_tone(1), None, supplies)
    assert fake_doubao.requests == []


def test_a_key_file_written_like_a_shell_env_file_is_read(
    fake_doubao: FakeDoubao, supplies: Supplies
) -> None:
    """用户原来的密钥文件（带整行注释、export、引号，编辑器存成带 BOM 的也行）原样挪进来就能用。"""
    text = '\ufeff# 豆包语音\nexport VOLC_SPEECH_API_KEY="quoted-key"\n'
    put_key(supplies.keys, text=text)
    doubao.recognize(_tone(1), None, supplies)
    assert fake_doubao.requests[0][1]["X-Api-Key"] == "quoted-key"


@pytest.mark.parametrize(
    "line", ["VOLC_SPEECH_API_KEY=secret-1 # 豆包", "VOLC_SPEECH_API_KEY=“secret-1”"]
)
def test_a_key_with_spaces_or_odd_characters_stops_without_echoing_it(
    fake_doubao: FakeDoubao, supplies: Supplies, line: str
) -> None:
    """行尾注释、中文引号会混进密钥：发出去之前就停下说清，提示里不带密钥。"""
    put_key(supplies.keys, text=line + "\n")
    with pytest.raises(SpeechUnavailable, match="行尾注释") as stop:
        doubao.recognize(_tone(1), None, supplies)
    assert "secret-1" not in str(stop.value)
    assert fake_doubao.requests == []


@pytest.mark.parametrize("trouble", ["unreadable", "not-utf8"])
def test_a_key_file_that_cannot_be_read_says_which_file(
    fake_doubao: FakeDoubao, supplies: Supplies, trouble: str
) -> None:
    path = put_key(supplies.keys)
    if trouble == "unreadable":
        path.chmod(0o000)
    else:
        path.write_bytes(b"VOLC_SPEECH_API_KEY=\xff\xfe\n")
    try:
        with pytest.raises(SpeechUnavailable, match=str(path)):
            doubao.recognize(_tone(1), None, supplies)
    finally:
        path.chmod(0o600)
    assert fake_doubao.requests == []


def test_a_key_file_without_the_key_says_so(fake_doubao: FakeDoubao, supplies: Supplies) -> None:
    put_key(supplies.keys, text="OTHER=1\n")
    with pytest.raises(SpeechUnavailable, match="VOLC_SPEECH_API_KEY"):
        doubao.recognize(_tone(1), None, supplies)


def test_the_key_never_reaches_the_log(
    fake_doubao: FakeDoubao, supplies: Supplies, caplog: pytest.LogCaptureFixture
) -> None:
    put_key(supplies.keys)
    with caplog.at_level("DEBUG"):
        doubao.recognize(_tone(1), "ko", supplies)
    assert caplog.records and KEY not in caplog.text
