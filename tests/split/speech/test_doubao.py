"""云端引擎豆包语音：压音频、提交、等结果、读句子；密钥由调用方从设置层取来（见 test_config）。
对的是本机 127.0.0.1 上的假服务（见 conftest 的 fake_doubao），不连真服务、不花钱；真服务的效果由
用户用全局命令实测。"""

from collections.abc import Callable
from pathlib import Path

import numpy as np
import pytest

from tests.conftest import FakeDoubao, write_track
from vidoc.split.sound import contract as sound_contract
from vidoc.split.speech.contract import SpeechUnavailable, Supplies
from vidoc.split.speech.impl import doubao
from vidoc.timeline.ids import Span

RATE = sound_contract.RATE
# 写一条这么多秒的音轨，给出它和整条的时间段
Tone = Callable[[float], tuple[Path, Span]]

KEY = "test-key-123"


@pytest.fixture
def supplies(tmp_path: Path) -> Supplies:
    return Supplies(models=tmp_path / "home" / "models", key=KEY)


@pytest.fixture
def tone(tmp_path: Path) -> Tone:
    def write(seconds: float) -> tuple[Path, Span]:
        t = np.arange(int(seconds * RATE)) / RATE
        track = write_track(tmp_path / "track.wav", 0.3 * np.sin(2 * np.pi * 220 * t))
        return track, Span(0, round(seconds * 1000))

    return write


def test_sentences_come_back_with_their_times(
    tone: Tone, fake_doubao: FakeDoubao, supplies: Supplies
) -> None:
    fake_doubao.utterances = [
        {"start_time": 120, "end_time": 980, "text": "第一句"},
        {"start_time": 1_200, "end_time": 2_400, "text": "第二句"},
    ]
    language, lines = doubao.recognize(*tone(3), None, supplies)
    assert language is None
    assert [(x.start_ms, x.end_ms, x.text) for x in lines] == [
        (120, 980, "第一句"),
        (1_200, 2_400, "第二句"),
    ]


def test_the_audio_goes_up_as_a_small_mp3_of_the_same_length(
    tone: Tone, fake_doubao: FakeDoubao, supplies: Supplies
) -> None:
    """音频按音轨原样的采样率压成 MP3、base64 放进提交请求；时长不变，时间才对得上。"""
    doubao.recognize(*tone(3), None, supplies)
    sent = fake_doubao.submitted[0]
    assert sent["audio"]["format"] == "mp3"
    assert fake_doubao.heard_seconds() == pytest.approx(3, abs=0.1)
    assert fake_doubao.heard_rate() == RATE
    assert len(sent["audio"]["data"]) < 3 * 48_000 / 8 * 4 / 3 * 1.2  # 约 48 kbps
    assert sent["request"]["show_utterances"] is True


def test_only_the_span_heard_goes_up(
    tone: Tone, fake_doubao: FakeDoubao, supplies: Supplies
) -> None:
    track, _ = tone(3)
    doubao.recognize(track, Span(1_000, 2_500), None, supplies)
    assert fake_doubao.heard_seconds() == pytest.approx(1.5, abs=0.1)


def test_one_task_is_submitted_then_asked_about_with_the_same_id(
    tone: Tone, fake_doubao: FakeDoubao, supplies: Supplies
) -> None:
    fake_doubao.busy = 3
    doubao.recognize(*tone(1), None, supplies)
    paths = [path for path, _ in fake_doubao.requests]
    assert paths[0].endswith("/submit") and all(p.endswith("/query") for p in paths[1:])
    assert fake_doubao.queries == 4, "还在排队、处理时隔一会儿再问"
    ids = {headers["X-Api-Request-Id"] for _, headers in fake_doubao.requests}
    assert len(ids) == 1
    for _, headers in fake_doubao.requests:
        assert headers["X-Api-Key"] == KEY
        assert headers["X-Api-Resource-Id"] == "volc.seedasr.auc"


def test_a_language_given_is_sent_the_way_the_service_writes_it(
    tone: Tone, fake_doubao: FakeDoubao, supplies: Supplies
) -> None:
    """不给语言时豆包只认中英文和几种方言，韩语会被编成中英文而且不报错；给了就按它听。"""
    language, _ = doubao.recognize(*tone(1), "ko", supplies)
    assert fake_doubao.submitted[0]["audio"]["language"] == "ko-KR"
    assert language == "ko"
    doubao.recognize(*tone(1), None, supplies)
    assert "language" not in fake_doubao.submitted[1]["audio"]


def test_silent_audio_gives_no_sentences(
    tone: Tone, fake_doubao: FakeDoubao, supplies: Supplies
) -> None:
    fake_doubao.query_code = "20000003"
    assert doubao.recognize(*tone(1), None, supplies) == (None, [])


def test_a_refused_request_stops_with_the_reason_but_never_the_key(
    tone: Tone, fake_doubao: FakeDoubao, supplies: Supplies
) -> None:
    fake_doubao.refuse = (401, "45000030", "requested resource not granted")
    with pytest.raises(SpeechUnavailable) as stop:
        doubao.recognize(*tone(1), None, supplies)
    assert "45000030" in str(stop.value) and "not granted" in str(stop.value)
    assert KEY not in str(stop.value)


def test_a_task_that_fails_on_the_service_stops_with_its_code(
    tone: Tone, fake_doubao: FakeDoubao, supplies: Supplies
) -> None:
    fake_doubao.query_code = "45000151"  # 官方错误码：音频格式不正确
    with pytest.raises(SpeechUnavailable, match="45000151"):
        doubao.recognize(*tone(1), None, supplies)


def test_text_without_sentence_times_is_not_taken_as_silence(
    tone: Tone, fake_doubao: FakeDoubao, supplies: Supplies
) -> None:
    """说转完了、有文字却没有按句的时间：读不懂就停下，不当成没人说话。"""
    fake_doubao.utterances, fake_doubao.text = [], "有字没有时间"
    with pytest.raises(SpeechUnavailable, match="读不懂"):
        doubao.recognize(*tone(1), None, supplies)


def test_waiting_has_a_limit(
    tone: Tone, fake_doubao: FakeDoubao, supplies: Supplies, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_doubao.busy = 10**6
    monkeypatch.setattr(doubao, "WAIT_SECONDS", 0.0)
    with pytest.raises(SpeechUnavailable, match="等"):
        doubao.recognize(*tone(1), None, supplies)


def test_an_unreachable_service_stops_with_a_clear_reason(
    tone: Tone, supplies: Supplies, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(doubao, "URL", "http://127.0.0.1:9/api/v3/auc/bigmodel")
    with pytest.raises(SpeechUnavailable, match="连不上豆包语音"):
        doubao.recognize(*tone(1), None, supplies)


def test_the_key_never_reaches_the_log(
    tone: Tone, fake_doubao: FakeDoubao, supplies: Supplies, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level("DEBUG"):
        doubao.recognize(*tone(1), "ko", supplies)
    assert caplog.records and KEY not in caplog.text
