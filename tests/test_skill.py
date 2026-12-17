"""skill/ 是 agent 的读法：SKILL.md 每次都读，audio.md 问到声音才读，speech.md 读转写时才读。
写的命令、写法、路径规则必须和代码一致。"""

import re
from pathlib import Path

import pytest

from vidoc import workspace
from vidoc.cli import main
from vidoc.split.sound.contract import RATE
from vidoc.split.speech import core as speech_core
from vidoc.split.speech import step as speech_step
from vidoc.split.speech.contract import Ask
from vidoc.split.speech.impl import doubao, whisper_cpp
from vidoc.timeline.ids import Span, parse_span, timestamp
from vidoc.watch.audio.contract import TRANSCRIPTS, minute_files, transcript_file, zoom_files
from vidoc.watch.audio.core import (
    COLUMNS,
    HIGH_HZ,
    LOW_HZ,
    PICTURE_COLUMN,
    PICTURE_SHOWN_BYTES,
    RISE_SHOWN_TO_DB,
    TABLE_ROWS,
    TEMPO_FROM_MS,
    Picture,
    parse_grid,
    zoom_window,
)
from vidoc.watch.audio.impl.tempo import HIGH_BPM, KEEP, LOW_BPM
from vidoc.watch.detail.core import CROP_EXAMPLE, MAX_CELLS, WAYS
from vidoc.watch.grid.contract import extra_file

SKILL = Path(__file__).parents[1] / "skill"
GUIDE = (SKILL / "SKILL.md").read_text(encoding="utf-8")
AUDIO = (SKILL / "audio.md").read_text(encoding="utf-8")
SPEECH = (SKILL / "speech.md").read_text(encoding="utf-8")
REMAKE = (SKILL / "remake.md").read_text(encoding="utf-8")


def test_guide_opens_with_the_skill_header_every_client_reads() -> None:
    head = re.match(r"---\nname: vidoc\ndescription: (.+)\n---\n", GUIDE)
    assert head is not None
    assert len(head.group(1)) <= 1024  # 客户端对描述长度的上限


def test_every_command_the_guide_names_exists() -> None:
    named = set(re.findall(r"`vidoc ([a-z]+)", GUIDE))
    assert {"browse", "frame", "audio", "speech", "list", "rm", "clean"} <= named
    for command in named:
        with pytest.raises(SystemExit) as e:
            main([command, "--help"])
        assert e.value.code == 0, f"vidoc {command} 不是现有的命令"


def test_guide_teaches_the_forms_and_paths_the_code_uses() -> None:
    for example, _, _ in WAYS:
        assert f"`{example}`" in GUIDE
    assert f"{MAX_CELLS} 帧" in GUIDE
    assert f"`--crop {CROP_EXAMPLE}`" in GUIDE
    assert "`--sheet`" in GUIDE
    assert f"`{extra_file(5)}`" in GUIDE and f"`{extra_file(74)}`" in GUIDE


def test_guide_carries_what_used_to_be_repeated_in_every_map() -> None:
    assert "可能停在转场或数字滚动的中途" in GUIDE
    assert "+N" in GUIDE


def test_guide_leaves_token_costs_out() -> None:
    """干活的 AI 不需要知道 token：各家模型算法不同，写进去它只会乱猜。"""
    for page in (GUIDE, SPEECH, REMAKE):
        assert "token" not in page.lower()


def test_guide_sends_sound_questions_to_vidoc_audio_and_its_page() -> None:
    assert "`vidoc audio <视频或音频文件> [起..止]... [--grid BPM@时间]`" in GUIDE
    assert (
        "`vidoc speech <视频或音频文件> [起..止]... [--engine whisper|doubao] [--language 代码]`"
        in GUIDE
    )
    assert "和本文件同一目录的 `audio.md`（不在视频目录里）" in GUIDE
    assert "退出码 4" in GUIDE


def test_guide_names_the_engines_and_languages_the_command_takes() -> None:
    """SKILL 写的引擎、密钥文件、语言例子，和命令认的一致：改了引擎或密钥位置，这里先报错。"""
    for engine in speech_step.ENGINES:
        assert engine in GUIDE
    assert doubao.KEY is not None
    assert f"`~/.vidoc/{workspace.KEYS}/doubao.env`" in GUIDE
    assert f"`{doubao.KEY.variable}=…`" in GUIDE
    written = GUIDE + SPEECH
    for engine, code in re.findall(r"(?:--engine ([a-z]+) )?--language ([a-z]+)", written):
        speech_step.check(Ask(engine=engine or speech_step.DEFAULT_ENGINE, language=code))


def test_the_model_size_is_written_as_the_download_says(capsys: pytest.CaptureFixture[str]) -> None:
    """模型多大，SKILL、README、帮助写的和第一次下载时的提示同一个数。"""
    readme = (Path(__file__).parents[1] / "README.md").read_text(encoding="utf-8")
    with pytest.raises(SystemExit):
        main(["speech", "--help"])
    for text in (GUIDE, readme, capsys.readouterr().out):
        found = re.findall(r"下载约\s*(\d+)\s*MB", text)
        assert found and set(found) == {str(round(whisper_cpp.MODEL_SIZE / 1_000_000))}, found


def test_guide_lays_out_tools_and_costs_without_a_route() -> None:
    """工具箱：每条命令给什么、怎么来、代价，客观写出，不定先后、不劝不拦（系统纲领）。代价只写
    量级：按这个视频估的耗时由能力表算、写在 info、地图和首次概况里，SKILL 不抄它的数，调了参数
    也不用跟着改。"""
    for word in ("先跑", "默认用", "优先", "不要", "地图 → 全貌图"):
        assert word not in GUIDE, word
    for page in (AUDIO, SPEECH, REMAKE):
        assert "不要" not in page and "先跑" not in page
    for command in ("info", "frame", "browse", "audio", "speech"):
        assert f"| `vidoc {command} <" in GUIDE, command
    assert re.search(r"每分钟约 [0-9.]+ 秒", GUIDE) is None
    assert "估的耗时，写在 `vidoc info`、地图和第一次的概况里" in GUIDE


def test_guide_offers_the_whole_video_overview() -> None:
    """整片均匀 30 格的全貌图是一张图（第三轮：52 分钟的课有 105 张主线图，实际 8 张图加转写就答完
    了）。示例写法命令收得下。"""
    example = "0:00..52:18.837"
    assert f"`{example}`" in GUIDE
    span = parse_span(example)
    assert (span.start_ms, span.end_ms) == (0, 3_138_837)


def test_transcript_is_read_from_its_own_page() -> None:
    """转写全文怎么读在 speech.md，和 audio.md 同一种做法：SKILL.md 只留选引擎时要的事实和一句指向，
    不碰转写的问题（动效、录屏）不必每次读进来；audio.md 也不重复（第七轮试用：SKILL 涨到 7.7k 字，
    读转写占约 1.3k）。"""
    assert f"`{TRANSCRIPTS}/`" in GUIDE
    assert "和本文件同一目录的 `speech.md`（不在视频目录里）" in GUIDE
    notes = ("画面上的字是原文", "没转出来不等于没人说、没人唱", "带 ♪ 的是唱的", "## 单独转写一段")
    for note in notes:
        assert note in SPEECH and note not in GUIDE and note not in AUDIO, note
    assert "单独转写" not in AUDIO  # 只听一段是 vidoc speech 的事
    for engine, language, span in (
        ("whisper", None, None),
        ("doubao", "ko", None),
        ("whisper", None, parse_span("1:29..1:55")),
    ):
        name = transcript_file(speech_core.key(engine, language, span))
        assert f"`{name.removeprefix(f'{TRANSCRIPTS}/')}`" in SPEECH, name


def test_audio_files_are_named_where_the_client_decides_to_load_the_skill() -> None:
    """客户端按描述决定要不要加载 skill：拿到配乐的 agent 要从描述里看出 vidoc 也看音频文件。"""
    description = GUIDE.split("description:", 1)[1].split("\n", 1)[0]
    assert "音频文件" in description and "MP3" in description
    assert Picture.ABSENT.value in AUDIO  # 音频文件的表头怎么写，audio.md 照原样告诉它


def test_audio_page_matches_the_files_and_numbers_the_code_uses() -> None:
    chart, table = minute_files(0)
    zoom_chart, _ = zoom_files(44_000, 50_000)
    for path in (chart, table, zoom_chart, "audio/track.wav"):
        assert f"`{path.removeprefix('audio/')}`" in AUDIO, path
    assert f"{RATE} Hz" in AUDIO and f"{RATE // 2_000} kHz" in AUDIO  # 音轨只含一半采样率以下
    assert (
        f"<{LOW_HZ} Hz" in AUDIO and f"{LOW_HZ}–{HIGH_HZ} Hz" in AUDIO and f">{HIGH_HZ} Hz" in AUDIO
    )
    assert f"最多约 {TABLE_ROWS} 行" in AUDIO
    assert all(f"`{c}`" in AUDIO for c in (*COLUMNS, PICTURE_COLUMN))
    assert f"0 到 {RISE_SHOWN_TO_DB} dB" in AUDIO
    low, high = PICTURE_SHOWN_BYTES
    assert f"从 {low} 到 {high // 10_000} 万字节" in AUDIO
    assert f"在 {LOW_BPM}–{HIGH_BPM} BPM 里找，每分钟最多 {KEEP} 个" in AUDIO
    assert f"不到 {TEMPO_FROM_MS // 1_000} 秒的分钟不估" in AUDIO
    assert "token" not in AUDIO.lower()


def test_grid_examples_are_accepted_by_the_command() -> None:
    """skill 里写的拍网格示例，命令收得下。"""
    examples = re.findall(r"--grid (\d\S*?)`", GUIDE + AUDIO + REMAKE)  # 写法说明里的 BPM@时间 不算
    examples += re.findall(r"`(\d[\d.]*@[\d:.]+)`", GUIDE)
    assert len(examples) >= 2
    for text in examples:
        parse_grid(text)


def test_the_remake_combo_is_read_from_its_own_page() -> None:
    """学一支片子的手法再做一支（第一个套餐，《冰与熔》实测）单独一页，SKILL 只在描述和问题表里
    指过去；页里写的命令、时间段和行距是命令真的会做的，指向 audio.md 的那一节在。量剪点、拍上的
    画面这两种用法别的问题也用得上，写在 audio.md，这一页不重复。"""
    description = GUIDE.split("description:", 1)[1].split("\n", 1)[0]
    assert "剪法" in description
    assert "和本文件同一目录的 `remake.md`（不在视频目录里）" in GUIDE
    for command in set(re.findall(r"`vidoc ([a-z]+)", REMAKE)):
        with pytest.raises(SystemExit) as e:
            main([command, "--help"])
        assert e.value.code == 0, f"vidoc {command} 不是现有的命令"
    for text in re.findall(r"[ `](\d[\d:.]*\.\.\d[\d:.]*)", REMAKE):
        parse_span(text)
    for seconds, every in ((21.037, 0.5), (6, 0.1), (3, 0.05)):
        assert zoom_window(Span(0, round(seconds * 1_000)), 3_600_000)[1] == every * 1_000
    assert (
        "整段放大每行 0.5 秒" in REMAKE and "不超过 6 秒是每行 0.1 秒，3 秒是每行 0.05 秒" in REMAKE
    )
    for section in re.findall(r"`audio\.md` 的\"(.+?)\"", REMAKE):
        assert f"### {section}\n" in AUDIO, section
    for method in ("两种情况会读偏", "60 ÷ BPM"):
        assert method in AUDIO and method not in REMAKE, method
    bpm, first = 97.06, 0.031  # audio.md 里第 8 拍的例子
    assert f"第 8 拍在 {first + 8 * 60 / bpm:.3f} 秒" in AUDIO


def test_audio_page_examples_are_what_the_command_does() -> None:
    """audio.md 里写的放大示例：时间段能被命令接受，说的行距和对齐后的起止和代码算的一样。"""
    examples = re.findall(
        r"`(?:vidoc audio <视频> )?([\d:.]+\.\.[\d:.]+)`[^。`]*?每行 ([\d.]+) 秒", AUDIO
    )
    assert len(examples) >= 2
    for text, every in examples:
        window, step_ms = zoom_window(parse_span(text), 3_600_000)
        assert step_ms == round(float(every) * 1_000), text
        if window != parse_span(text):
            assert f"从 {timestamp(window.start_ms)} 排到 {timestamp(window.end_ms)}" in AUDIO
