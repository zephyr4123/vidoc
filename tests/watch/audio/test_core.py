"""声音图表的纯逻辑：分钟窗口、行距和刻度、逐行的分贝和画面变化、最响的时刻、转写编号、节拍候选、
逐秒表的排版、agent 写回的拍网格。"""

from fractions import Fraction

import pytest

from tests.conftest import beat_cells
from vidoc.timeline.ids import Span
from vidoc.watch.audio.core import (
    Frames,
    Grid,
    GridError,
    Heard,
    Levels,
    Picture,
    Sentence,
    Tempo,
    beat_marks,
    grid_note,
    label,
    loudest,
    minutes,
    parse_grid,
    row_step,
    rows,
    speech_status,
    table,
    tempo_notes,
    ticks,
    titles,
    transcript,
    zoom_window,
)

# 每 10 毫秒一格的均方功率：1.0 是 0 dBFS，0.01 是 -20 dBFS
LOUD, QUIET = 1.0, 0.01


def levels(full: list[float], start_ms: int = 0, rise: list[float] | None = None) -> Levels:
    zeros = [0.0] * len(full)
    return Levels(
        start_ms, full, [p / 2 for p in full], [p / 4 for p in full], zeros, rise or zeros
    )


def test_minutes_cover_the_video_and_the_last_one_is_cut_at_the_end() -> None:
    assert minutes(89_000) == [Span(0, 60_000), Span(60_000, 89_000)]
    assert minutes(60_000) == [Span(0, 60_000)]
    assert minutes(60_001) == [Span(0, 60_000), Span(60_000, 60_001)]


@pytest.mark.parametrize(
    ("span_ms", "most", "expected"),
    [(60_000, 60, 1_000), (6_000, 60, 100), (1_000, 60, 20), (30_000, 60, 500),
     (600_000, 60, 10_000), (10, 60, 10), (60_000, 12, 5_000), (6_000, 12, 500),
     (60_000, 1_200, 50)],
)  # fmt: skip
def test_row_step_is_the_smallest_round_step_that_fits(
    span_ms: int, most: int, expected: int
) -> None:
    """一分钟的表每行 1 秒、图每 5 秒一个标签；放大的一段按长短取，不超过 most 格。"""
    assert row_step(span_ms, most) == expected


@pytest.mark.parametrize(
    ("span", "duration", "expected"),
    [(Span(44_000, 50_000), 89_000, (Span(44_000, 50_000), 100)),
     (Span(995, 1_025), 89_000, (Span(990, 1_030), 10)),
     (Span(5, 400), 89_000, (Span(0, 400), 10)),
     (Span(1_000, 2_994), 2_995, (Span(1_000, 2_995), 50))],
)  # fmt: skip
def test_a_zoom_is_widened_to_whole_rows_and_cut_at_the_end(
    span: Span, duration: int, expected: tuple[Span, int]
) -> None:
    """起点往前、终点往后对齐到行距，行与行不共用格子；终点不超过片尾。"""
    assert zoom_window(span, duration) == expected


def test_label_writes_whole_seconds_as_ids_and_the_rest_as_timestamps() -> None:
    assert label(5_000, 1_000) == "0:05"
    assert label(5_500, 500) == "0:05.50"
    assert label(5_000, 500) == "0:05.00"  # 同一张表里写法一致


def test_ticks_of_a_minute_are_every_second_with_a_label_every_five() -> None:
    t = ticks(Span(0, 60_000), 1_000)
    assert t.minor == list(range(0, 60_001, 1_000))
    assert t.major == list(range(0, 60_001, 5_000))
    assert t.labels[:3] == ["0:00", "0:05", "0:10"]


def test_ticks_of_a_zoom_follow_its_length() -> None:
    t = ticks(Span(44_000, 50_000), 100)
    assert t.minor[:3] == [44_000, 44_100, 44_200] and t.minor[-1] == 50_000
    assert t.major[:3] == [44_000, 44_500, 45_000]
    assert t.labels[:3] == ["0:44.00", "0:44.50", "0:45.00"]


def test_labels_are_written_at_their_own_step() -> None:
    """很短的一段，落在整秒上的标签也写精确时间，和表里的行一致。"""
    assert ticks(Span(44_000, 44_010), 10).labels == ["0:44.00", "0:44.01"]


def test_rows_average_power_and_keep_the_loudest_cell_as_peak() -> None:
    # 一秒 100 格：前 99 格很轻，最后一格很响（一记短促的重击）
    lv = levels([QUIET] * 99 + [LOUD] + [0.0] * 100, rise=[0.0] * 99 + [20.0] + [0.5] * 100)
    first, second = rows(lv, Span(0, 2_000), 1_000)
    assert (first.rise_db, second.rise_db) == (20.0, 0.5)  # 起音取这一行里最强的一格
    assert first.start_ms == 0 and second.start_ms == 1_000
    assert first.peak_db == pytest.approx(0.0)
    assert first.mean_db == pytest.approx(-17.0, abs=0.1)  # 重击在均值里被摊薄
    assert first.low_db == pytest.approx(first.mean_db - 3.0, abs=0.1)
    assert first.high_db == -90.0
    assert (second.mean_db, second.peak_db) == (-90.0, -90.0)  # 数字静音记作 -90


def test_rows_start_from_the_window_not_from_the_levels() -> None:
    lv = levels([QUIET] * 100 + [LOUD] * 100, start_ms=43_000)  # 分析时前后多留了一段
    (row,) = rows(lv, Span(44_000, 45_000), 1_000)
    assert row.start_ms == 44_000 and row.mean_db == pytest.approx(0.0)


def test_rows_take_the_frame_with_the_most_new_information() -> None:
    """画面变化：这一行里开始显示的帧，取新增信息最多的一帧；没有帧在这一行开始为空（画面没换）。"""
    lv = levels([QUIET] * 300)
    frames = Frames(ms=[0, 400, 800, 1_200, 1_700], info=[5_000, 48, 300, 47, 900])
    assert [r.picture_bytes for r in rows(lv, Span(0, 3_000), 1_000, frames)] == [5_000, 900, None]
    assert all(r.picture_bytes is None for r in rows(lv, Span(0, 3_000), 1_000))


def test_loudest_is_the_earliest_loudest_cell() -> None:
    lv = levels([QUIET, LOUD, QUIET, LOUD])
    assert loudest(lv, Span(0, 40)) == (10, 0.0)
    assert loudest(lv, Span(20, 40)) == (30, 0.0)


def test_levels_that_do_not_cover_the_window_are_a_bug() -> None:
    """缺的部分不能当成静音：分析结果没盖住要画的那段，是算错了。"""
    with pytest.raises(ValueError, match="没有盖住"):
        rows(levels([QUIET] * 100), Span(0, 2_000), 1_000)


def test_speech_status_reads_the_same_in_tables_and_command_output() -> None:
    engine = "whisper.cpp ggml-small.bin"
    assert speech_status(engine, None, []) == "转写：没有识别出（whisper.cpp ggml-small.bin）"
    said = ["第一句", "第二句"] * 14
    assert speech_status(engine, "zh", said) == "转写：28 句（whisper.cpp ggml-small.bin，语言 zh）"
    # 引擎不定一种语言（豆包不给语言时按中英文和方言听）就不写语言
    assert speech_status("豆包", None, said) == "转写：28 句（豆包）"
    assert speech_status(engine, "zh", said, here=3) == (
        "转写：这一段 3 句，全片 28 句（whisper.cpp ggml-small.bin，语言 zh）"
    )


def test_speech_status_counts_the_lines_marked_as_sung() -> None:
    """whisper 把唱的词标上 ♪：数出来写在状态里，agent 一眼看出转写的多半是歌词。"""
    sung = ["♪ 我们走吧 ♪", "♫ la la", "旁白一句", "♪ 再来一遍"]
    assert speech_status("e", "zh", sung) == "转写：4 句，其中 3 句带 ♪（e，语言 zh）"
    assert speech_status("e", "zh", sung, here=1) == (
        "转写：这一段 1 句，全片 4 句，其中 3 句带 ♪（e，语言 zh）"
    )


def test_tempo_notes_list_the_candidates_strongest_first() -> None:
    zh, en = tempo_notes([Tempo(75.0, 388, 0.35), Tempo(150.0, 391, 0.27)])
    assert zh == (
        "节拍候选（起音的自相关，强的在前）：75.00 BPM，第 0 拍 0:00.388，强度 0.35；"
        "150.00 BPM，第 0 拍 0:00.391，强度 0.27。"
    )
    assert en == "tempo candidates: 75.00 BPM from 0:00.388 (0.35), 150.00 BPM from 0:00.391 (0.27)"
    assert tempo_notes(None) == ("节拍候选：不到 10 秒，不估。", "tempo: under 10 s, not estimated")
    # 起音有，只是不成周期（一下响声、几下零星的点击）：不能说成没有起音
    assert tempo_notes([]) == ("节拍候选：起音没有重复的周期。", "tempo: no repeating onset period")


def test_the_picture_line_tells_overlaid_not_taken_and_no_picture_apart() -> None:
    """表和命令输出同一种说法；音频文件不叫人先跑 browse（它没有画面可拆）。"""
    said = "画面变化：已叠进图表（每帧新增的信息，字节）"
    assert Picture.of(has_picture=True, measured=True).value == said
    assert (
        Picture.of(has_picture=True, measured=False).value
        == "画面变化：没有（逐秒浏览 vidoc browse 时逐帧记下，之后叠进图表）"
    )
    assert Picture.of(has_picture=False, measured=False).value == "画面：没有（音频文件）"


def _minute_table(
    heard: Heard | None, frames: Frames | None = None, grid: Grid | None = None
) -> str:
    lv = levels([QUIET] * 100 + [LOUD] * 100 + [0.0] * 100, rise=[0.0] * 100 + [30.0] + [0.0] * 199)
    window = Span(0, 3_000)
    return table(
        title="第 0 分钟的声音（0:00–0:02）",
        chart="m0000.png",
        window=window,
        lines=rows(lv, window, 1_000, frames, grid),
        step_ms=1_000,
        peak=loudest(lv, window),
        heard=heard,
        picture=Picture.of(has_picture=True, measured=frames is not None),
        tempo_note="节拍候选：不到 10 秒，不估。",
        grid=grid,
    )


def test_table_has_one_row_a_second_and_a_bar_for_the_mean() -> None:
    text = _minute_table(None)
    assert text.startswith("# 第 0 分钟的声音（0:00–0:02）\n\n")
    assert (
        "图：`m0000.png`。每行 1 秒。最响：0:01.00，0 dB。转写：未做。"
        "画面变化：没有（逐秒浏览 vidoc browse 时逐帧记下，之后叠进图表）。\n节拍候选："
    ) in text
    lines = text.split("```text\n")[1].split("```")[0].splitlines()
    assert lines[0].split() == ["时间", "均", "峰", "低", "中", "高", "起"]
    assert lines[1].split() == ["0:00", "-20", "-20", "-23", "-26", "-90", "0", "█" * 13]
    assert lines[2].split() == ["0:01", "0", "0", "-3", "-6", "-90", "30", "█" * 20]
    assert lines[3].split() == ["0:02", "-90", "-90", "-90", "-90", "-90", "0"]


def test_picture_change_is_one_more_column_once_frames_are_taken() -> None:
    frames = Frames(ms=[0, 400, 1_200, 1_700], info=[11_301, 48, 47, 900])
    text = _minute_table(None, frames)
    assert "画面变化：已叠进图表（每帧新增的信息，字节）。" in text
    lines = text.split("```text\n")[1].split("```")[0].splitlines()
    assert lines[0].split() == ["时间", "均", "峰", "低", "中", "高", "起", "画"]
    assert lines[1].split()[6:] == ["0", "11301", "█" * 13]  # 五位数也和前一列隔开
    assert lines[2].split()[6:] == ["30", "900", "█" * 20]
    assert lines[3].split()[6:] == ["0", "-"]  # 这一秒没有新的一帧


def test_sentences_sit_under_the_row_where_they_start_in_this_table() -> None:
    said = [
        Sentence(1, 0, 400, "上一段说过来的"),  # 和窗口重叠，挂在第一行下面
        Sentence(2, 1_200, 2_600, "第二句"),
        Sentence(3, 5_000, 6_000, "不在这一段"),
    ]
    text = _minute_table(Heard("whisper.cpp ggml-small.bin", "zh", said))
    assert "转写：这一段 2 句，全片 3 句（whisper.cpp ggml-small.bin，语言 zh）。" in text
    body = text.split("```text\n")[1].split("```")[0].splitlines()
    # 句子的起止照模型给的写，原样写回 vidoc audio 就能放大这一句
    assert body[2].strip() == "[1] 0:00.00..0:00.40 上一段说过来的"
    assert body[4].strip() == "[2] 0:01.20..0:02.60 第二句"
    assert "不在这一段" not in text


def test_transcribed_but_nothing_heard_is_said_plainly() -> None:
    table = _minute_table(Heard("whisper.cpp ggml-small.bin", None, []))
    assert "转写：没有识别出（whisper.cpp ggml-small.bin）。" in table


def test_the_transcript_alone_lists_every_sentence_as_the_tables_do() -> None:
    """只看人声时读它：一句一行，编号和起止的写法和表里一样，原样写回就放大这一句。只写事实，
    读法在 skill。只听一段的，标题写明是哪一段、从哪一刻起听。"""
    said = [Sentence(1, 3_200, 6_840, "第一句"), Sentence(2, 59_500, 61_200, "跨到下一分钟的")]
    text = transcript(Heard("whisper.cpp ggml-small.bin", "zh", said), None)
    assert text.startswith("# 转写\n\n转写：2 句（whisper.cpp ggml-small.bin，语言 zh）。\n")
    body = text.split("```text\n")[1].split("```")[0].splitlines()
    assert body == ["[1] 0:03.20..0:06.84 第一句", "[2] 0:59.50..1:01.20 跨到下一分钟的"]
    nothing = transcript(Heard("whisper.cpp ggml-small.bin", None, []), None)
    assert nothing == "# 转写\n\n转写：没有识别出（whisper.cpp ggml-small.bin）。\n"
    span = transcript(Heard("whisper.cpp ggml-small.bin", None, []), Span(89_000, 114_000))
    assert span.startswith("# 转写 1:29.00..1:54.00（从 1:29.00 起听）\n")


def test_titles_name_the_minute_or_the_span() -> None:
    assert titles(Span(60_000, 88_720), 1) == (
        "第 1 分钟的声音（1:00–1:28）",
        "minute 1  1:00–1:28",
    )
    # 放大的一段和命令里写的同一种写法，原样写回 vidoc audio、vidoc frame 就是这一段
    assert titles(Span(44_000, 50_000), None) == ("0:44.00..0:50.00 的声音", "0:44.00..0:50.00")


def test_a_grid_is_written_back_the_way_candidates_are_printed() -> None:
    """候选打印成"112.81 BPM，第 0 拍 0:00.401"，原样写回就是 112.81@0:00.401；BPM 按写的十进制数
    精确记。"""
    grid = parse_grid("112.81@0:00.401")
    assert grid == Grid(Fraction("112.81"), 401)
    assert grid_note(grid) == (
        "拍网格：112.81 BPM，第 0 拍 0:00.401。",
        "beats: 112.81 BPM, beat 0 at 0:00.401",
    )
    assert grid_note(parse_grid("120.0@1:00"))[0] == "拍网格：120 BPM，第 0 拍 1:00.00。"


@pytest.mark.parametrize(
    ("text", "said"),
    [("112.81", "看不懂"), ("112.81@", "看不懂"), ("@0:01", "看不懂"), ("abc@0:01", "看不懂"),
     ("1e3@0:01", "看不懂"), ("-5@0:01", "看不懂"), ("120@1:2", "看不懂"),
     ("120@0:01@0:02", "看不懂"), ("1234567@0:01", "看不懂"), ("1" * 5000 + "@0:01", "看不懂"),
     ("0@0:01", "大于 0"), ("0.00@0:01", "大于 0"), ("7000@0:00", "不到 10 毫秒")],
)  # fmt: skip
def test_a_grid_written_wrong_says_what_is_wrong(text: str, said: str) -> None:
    """和 --crop 一样，消息先写出是哪个选项、写的什么。"""
    with pytest.raises(GridError, match=said) as raised:
        parse_grid(text)
    assert str(raised.value).startswith(f"--grid {text}：")


def test_beats_are_counted_from_beat_zero_both_ways() -> None:
    """第 n 拍 = 第 0 拍 + n × 60000 / BPM 毫秒：之前的是负数；正好压在一行开头的那一拍归这一行。"""
    grid = Grid(Fraction(120), 1_000)
    assert grid.beats(1_000, 2_000) == range(0, 2)
    assert grid.beats(0, 1_000) == range(-2, 0)
    assert list(grid.beats(1_001, 1_500)) == []
    assert Grid(Fraction(120), 0).beats(500, 1_000) == range(1, 2)
    # 试用反馈的验收：112.81 BPM、第 0 拍 0:00.401，第 32 拍在 0:17.42，
    # 第 207、208 拍在 1:50.50、1:51.03
    real = Grid(Fraction("112.81"), 401)
    assert real.beats(17_400, 17_450) == range(32, 33)
    assert real.beats(110_480, 110_500) == range(207, 208)
    assert real.beats(111_020, 111_040) == range(208, 209)


@pytest.mark.parametrize(
    ("grid", "cells"),
    [(Grid(Fraction(40), 250), ["0", "1", ""]),  # 每 1.5 秒一拍：最后一秒没有拍
     (Grid(Fraction(150), 0), ["0–2", "3–4", "5–7"])],  # 一行几拍写首尾
)  # fmt: skip
def test_a_grid_adds_the_beat_column_and_says_which_grid(grid: Grid, cells: list[str]) -> None:
    text = _minute_table(None, grid=grid)
    note, _ = grid_note(grid)
    assert f"\n节拍候选：不到 10 秒，不估。\n{note}\n" in text
    assert list(beat_cells(text).values()) == cells


def test_the_beat_column_comes_after_the_picture_column() -> None:
    frames = Frames(ms=[0, 400, 1_200, 1_700], info=[11_301, 48, 47, 900])
    text = _minute_table(None, frames, Grid(Fraction(40), 250))
    lines = text.split("```text\n")[1].split("```")[0].splitlines()
    assert lines[0].split()[-2:] == ["画", "拍"]
    assert [line.split()[7:9] for line in lines[1:]] == [["11301", "0"], ["900", "1"], ["-"]]


def test_without_a_grid_there_is_no_beat_column() -> None:
    text = _minute_table(None)
    assert "拍网格" not in text
    assert text.split("```text\n")[1].splitlines()[0].split()[-1] == "起"


def test_beat_marks_number_beats_like_time_labels_and_thin_dense_lines() -> None:
    """图上每拍一条竖线；序号像时间标签一样挑着写（1、2、5、10……拍一个），不按小节；拍比图上能
    分开的还密，就只画写了序号的。"""
    grid = Grid(Fraction(120), 0)
    few = beat_marks(grid, Span(0, 3_000), most_lines=300)
    assert few.lines == [0, 500, 1_000, 1_500, 2_000, 2_500]
    assert few.labels == [(ms, n) for n, ms in enumerate(few.lines)]
    assert few.note == "beats: 120 BPM, beat 0 at 0:00.00"
    minute = beat_marks(grid, Span(0, 60_000), most_lines=300)
    assert len(minute.lines) == 120
    assert [n for _, n in minute.labels] == list(range(0, 120, 10))
    assert minute.note.endswith(", numbered every 10")
    thin = beat_marks(grid, Span(0, 60_000), most_lines=50)
    assert thin.lines == [ms for ms, _ in thin.labels]
    assert thin.note.endswith(", numbered every 10, lines only where numbered")
    before = beat_marks(Grid(Fraction(120), 10_000), Span(0, 3_000), most_lines=300)
    assert [n for _, n in before.labels] == [-20, -19, -18, -17, -16, -15]
    # 放大的一段不从整十拍开始：序号从这一段里第一个整十拍写起，不写到横轴外面去
    late = beat_marks(grid, Span(3_600, 60_000), most_lines=300)
    assert [n for _, n in late.labels] == list(range(10, 120, 10))
    assert all(3_600 <= ms < 60_000 for ms, _ in late.labels)
