"""有哪几层、已经有哪些：地图、vidoc info、命令输出末尾共用的说法。"""

import pytest

from vidoc import pipeline
from vidoc.watch.index import layers
from vidoc.watch.index.layers import Browsed, Charted, Have, Said, Shape

NOTHING = Have(
    browsed=None, picture_changes=False, charts=None, track=None, transcripts=(),
    overlaid=None, details=0, detail_size=0,
)  # fmt: skip
LECTURE = Shape(duration_ms=3_138_837, fps=27.85, sound=True)
WHISPER = Said("speech/whisper.md", "whisper.cpp ggml-small.bin", "zh", 516)


@pytest.mark.parametrize(
    ("seconds", "shown"),
    [(3, "不到 10 秒"), (22, "约 20 秒"), (54, "约 50 秒"), (56, "约 1 分钟"), (96, "约 1.5 分钟"),
     (193, "约 3 分钟")],
)  # fmt: skip
def test_estimates_are_written_as_an_order_of_magnitude(seconds: float, shown: str) -> None:
    assert layers.about(seconds) == shown


def test_the_speech_layer_names_every_engine_vidoc_has() -> None:
    """能力表里的转写引擎和转写这一步登记的一一对应：加了引擎，这里也要写上代价。"""
    assert {c.engine for c in layers.SPEECH.costs} == set(pipeline.SPEECH_ENGINES)


def test_a_new_video_shows_every_layer_with_its_cost() -> None:
    """52 分钟的课：耗时按片长估，云端引擎写明要上传。"""
    assert layers.summary(LECTURE, NOTHING) == [
        "已有：基本信息",
        "还没有：逐秒浏览 vidoc browse（约 1.5 分钟）；声音图表 vidoc audio（约 30 秒）；"
        "转写 vidoc speech（whisper 本地约 1.5 分钟 · 豆包云端约 4.5 分钟，音频要上传）",
    ]


def test_browsing_is_estimated_by_the_frames_it_decodes() -> None:
    """逐秒浏览要解码整片的每一帧：同样长的片子，60 帧/秒的要 30 帧/秒的两倍（1:55、60 帧/秒的
    宣传片实测 6 秒）；声音这几层只看片长。"""
    promo = Shape(duration_ms=115_605, fps=60, sound=True)
    assert layers.offer(layers.BROWSE, promo) == "逐秒浏览 vidoc browse（不到 10 秒）"
    slow = Shape(duration_ms=600_000, fps=30, sound=True)
    fast = Shape(duration_ms=600_000, fps=60, sound=True)
    assert layers.offer(layers.BROWSE, slow) == "逐秒浏览 vidoc browse（约 20 秒）"
    assert layers.offer(layers.BROWSE, fast) == "逐秒浏览 vidoc browse（约 40 秒）"
    assert layers.offer(layers.CHARTS, slow) == layers.offer(layers.CHARTS, fast)


def test_layers_a_file_cannot_have_are_not_offered() -> None:
    """音频文件没有逐秒浏览；没有音轨的视频没有声音图表和转写。"""
    song = Shape(duration_ms=180_000, fps=None, sound=True)
    assert "逐秒浏览" not in layers.summary(song, NOTHING)[1]
    mute = Shape(duration_ms=180_000, fps=30, sound=False)
    assert layers.summary(mute, NOTHING)[1] == "还没有：逐秒浏览 vidoc browse（不到 10 秒）"


def test_audio_names_only_the_layers_that_would_add_to_its_tables() -> None:
    """声音图表的状态只提会让表更丰富的：转写（句子）和逐秒浏览（画面变化列），最多一行；
    别的命令不提。"""
    line = layers.status("audio", LECTURE, NOTHING)
    assert line == (
        "还没有：转写 vidoc speech（whisper 本地约 1.5 分钟 · 豆包云端约 4.5 分钟，音频要上传），"
        "表里会多出句子；逐秒浏览 vidoc browse（约 1.5 分钟），表里会多出画面变化列"
    )
    both = Have(**{**NOTHING.__dict__, "picture_changes": True, "overlaid": WHISPER})
    assert layers.status("audio", LECTURE, both) is None
    for command in ("frame", "speech", "browse"):
        assert layers.status(command, LECTURE, NOTHING) is None


def test_the_listing_says_where_each_layer_is_what_made_it_and_its_size() -> None:
    have = Have(
        browsed=Browsed(mains=106, extras=1_204, budget=3000, size=81_000_000),
        picture_changes=True,
        charts=Charted(minutes=53, first="audio/m0000.png", zooms=2, size=12_300_000),
        track=138_400_000,
        transcripts=(WHISPER, Said("speech/doubao-ko.md", "豆包语音", "ko", 454)),
        overlaid=WHISPER,
        details=12,
        detail_size=3_400_000,
    )
    assert layers.listed(have) == [
        "- 基本信息：上面几行",
        "- 逐秒浏览：主线图 106 张、补充图 1204 张（`main/`、`extra/`，预算 3000，81.0 MB），"
        "逐秒的表在最后",
        "- 声音图表：每分钟一张图和一张逐秒表，共 53 分钟（`audio/m0000.png` 起，12.3 MB）；"
        "放大过 2 段（`audio/r…`）",
        "- 音轨：`audio/track.wav`，声音图表和转写都从它来，138.4 MB",
        "- 转写：`speech/whisper.md`（whisper.cpp ggml-small.bin，语言 zh，516 句）；"
        "`speech/doubao-ko.md`（豆包语音，语言 ko，454 句）",
        "- 声音图表叠的转写：`speech/whisper.md`",
        "- 细节：`detail/` 里 12 张，3.4 MB",
    ]
    assert layers.wanting(LECTURE, have) == []


def test_a_transcript_left_by_an_older_vidoc_is_named_as_such() -> None:
    """旧版留下的整片转写没有存档、没有单独的全文：照实写，也算一份。"""
    old = Said(None, "whisper.cpp ggml-small.bin", "en", 516)
    charts = Charted(minutes=1, first="audio/m0000.png", zooms=0, size=1_000)
    have = Have(**{**NOTHING.__dict__, "charts": charts, "transcripts": (old,), "overlaid": old})
    assert layers.listed(have)[2:] == [
        "- 转写：整片，whisper.cpp ggml-small.bin，语言 en，516 句；旧版留下的，没有单独的全文",
        "- 声音图表叠的转写：旧版留下的整片转写",
    ]
    assert layers.summary(LECTURE, have)[0] == "已有：基本信息、声音图表、转写 1 份"


def test_a_layer_whose_record_is_from_an_older_vidoc_is_neither_had_nor_missing() -> None:
    """一层只在已有、读不了的旧版记录、还没有其中一种里；地图单列一节，和 info、list 同一种说法。"""
    have = Have(**{**NOTHING.__dict__, "stale": (layers.CHARTS,)})
    assert layers.listed(have) == ["- 基本信息：上面几行"]
    assert layers.unreadable(have) == ["- 声音图表（vidoc audio 再跑一次时按新版重写）"]
    assert "声音图表" not in "".join(layers.wanting(LECTURE, have))
    assert layers.summary(LECTURE, have)[:2] == [
        "已有：基本信息",
        "读不了的旧版记录：声音图表（vidoc audio 再跑一次时按新版重写）",
    ]


def test_transcripts_are_stale_only_when_none_of_them_can_be_read() -> None:
    """转写按请求一份一份存，只有同样的请求才重转。一份都读不了：这一层是读不了的旧版记录，地图
    列出是哪几份；声音图表的状态行不再说转写还没有。"""
    old = ("speech/whisper.md", "speech/doubao-ko.md")
    have = Have(**{**NOTHING.__dict__, "stale": (layers.SPEECH,), "stale_transcripts": old})
    remade = "vidoc speech 同样的请求再跑一次时重转"
    assert layers.summary(LECTURE, have)[1] == f"读不了的旧版记录：转写（{remade}）"
    assert layers.unreadable(have) == [
        f"- 转写：`speech/whisper.md`、`speech/doubao-ko.md`（{remade}）"
    ]
    assert "转写" not in "".join(layers.wanting(LECTURE, have))
    assert "转写" not in (layers.status("audio", LECTURE, have) or "")


def test_transcripts_that_can_be_read_make_the_layer_had() -> None:
    """有读得了的就算已有，份数只数读得了的；读不了的那几份是细节，只在地图的那一行里写明。"""
    have = Have(
        **{
            **NOTHING.__dict__,
            "transcripts": (WHISPER,),
            "stale_transcripts": ("speech/doubao.md",),
        }
    )
    assert layers.summary(LECTURE, have)[0] == "已有：基本信息、转写 1 份"
    assert not layers.summary(LECTURE, have)[1].startswith("读不了")
    assert layers.listed(have)[1] == (
        "- 转写：`speech/whisper.md`（whisper.cpp ggml-small.bin，语言 zh，516 句）；读不了的旧版："
        "`speech/doubao.md`（vidoc speech 同样的请求再跑一次时重转）"
    )
    assert layers.unreadable(have) == []
