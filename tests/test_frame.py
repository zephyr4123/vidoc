"""端到端：vidoc frame 从原视频取出原尺寸画面，存进这个视频的 detail/。"""

import json
import re
import subprocess
from pathlib import Path

import av
import numpy as np
import pytest
from PIL import Image

from tests.conftest import MakeVideo, only_video
from vidoc import pipeline, video
from vidoc.cli import main
from vidoc.sheet import draw
from vidoc.sheet.layout import LIMITS, fit, positions


def _decoded(video: Path, index: int) -> np.ndarray:
    """原视频的第 index 帧（和 frames.json 的帧号同一种数法）。"""
    with av.open(str(video)) as c:
        for i, frame in enumerate(c.decode(video=0)):
            if i == index:
                return frame.to_ndarray(format="rgb24").astype(np.int16)
    raise AssertionError(f"原视频没有第 {index} 帧")


def _pixels(path: Path) -> np.ndarray:
    return np.asarray(Image.open(path).convert("RGB"), dtype=np.int16)


def _taken(out: str) -> dict[str, tuple[str, Path]]:
    """命令输出：每行 `写法 → 说明  路径`，按写法索引。"""
    lines = [line for line in out.splitlines() if " → " in line]
    parsed = {}
    for line in lines:
        text, _, rest = line.partition(" → ")
        desc, _, path = rest.rpartition("  ")
        parsed[text] = (desc, Path(path))
    return parsed


def test_frame_takes_full_size_frames_without_the_per_second_browse(
    plain_mp4: Path, vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """取帧只要取材：不拆整片、不出主线图和地图。"""
    assert main(["frame", str(plain_mp4), "0:01.5", "0:00..0:01"]) == 0
    work = only_video(vidoc_home)
    taken = _taken(capsys.readouterr().out)
    desc, path = taken["0:01.5"]  # 30 帧/秒：1.5 秒整正好是第 45 帧
    assert desc == "0:01.50" and path.name == "t00001500.jpg"
    assert path.parent == work / "detail" and Image.open(path).size == (320, 240)
    assert np.abs(_pixels(path) - _decoded(plain_mp4, 45)).mean() < 4
    assert taken["0:00..0:01"][0] == "0:00.00 至 0:00.967，共 30 帧，全取"
    assert sorted(p.name for p in work.iterdir()) == [".state", "README.md", "detail"]
    assert not (work / ".state" / "frames.json").exists()


def test_a_whole_second_is_its_last_frame_with_or_without_the_browse(
    plain_mp4: Path, vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """0:01 是第 1 秒的最后一帧，视频本身就有，不必先逐秒浏览；浏览过后它就是主线图上那一格，
    同一帧、同一个文件，直接返回不再解码。"""
    assert main(["frame", str(plain_mp4), "0:01"]) == 0
    _, before = _taken(capsys.readouterr().out)["0:01"]
    drawn = before.stat().st_mtime_ns
    work = only_video(vidoc_home)
    assert not (work / ".state" / "frames.json").exists()

    assert main(["browse", str(plain_mp4)]) == 0
    assert main(["frame", str(plain_mp4), "0:01"]) == 0
    _, after = _taken(capsys.readouterr().out)["0:01"]
    assert after == before and after.stat().st_mtime_ns == drawn
    second = json.loads((work / ".state/frames.json").read_text(encoding="utf-8"))["seconds"][1]
    assert after.name == f"t{second['ms']:08d}.jpg"
    assert np.abs(_pixels(after) - _decoded(plain_mp4, second["frame"])).mean() < 4


def test_break_cells_are_taken_once_the_video_is_browsed(
    plain_mp4: Path, vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """补充格的断点是逐秒浏览量出来的：没跑过就停下（退出码 2），说清它从哪来、这一秒的连续画面
    怎么取。"""
    assert main(["frame", str(plain_mp4), "0:00-1", "0:01.5"]) == 2
    err = capsys.readouterr().err
    assert "0:00-1：补充格" in err and "vidoc browse" in err and "0:00..0:01" in err
    assert not (only_video(vidoc_home) / "detail").exists()  # 有一个不对，就一个都不取

    assert main(["browse", str(plain_mp4)]) == 0
    capsys.readouterr()
    assert main(["frame", str(plain_mp4), "0:00-1"]) == 0
    frames = json.loads((only_video(vidoc_home) / ".state" / "frames.json").read_text())
    first = frames["seconds"][0]["breaks"][0]["ms"]
    assert _taken(capsys.readouterr().out)["0:00-1"][1].name == f"t{first:08d}.jpg"


def test_a_browse_record_from_an_older_vidoc_is_said_as_such(
    plain_mp4: Path, vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """逐秒浏览留下的记录是旧版 vidoc 的格式：补充格停下（退出码 2），和地图、info 说同一件事，
    再跑逐秒浏览按新版重写，不叫人删掉整个视频的产物；逐帧的显示时间只是省下拆包的记录，读不了就
    当场拆包，一段时间照常取。"""
    assert main(["browse", str(plain_mp4)]) == 0
    state = only_video(vidoc_home) / ".state"
    for record in ("frames.json", "info.json"):
        (state / record).write_text(json.dumps({"version": 0}), encoding="utf-8")
    capsys.readouterr()
    assert main(["frame", str(plain_mp4), "0:00-1"]) == 2
    err = capsys.readouterr().err
    assert "0:00-1：补充格" in err and "旧版" in err and "vidoc browse 再跑一次时按新版重写" in err
    assert "vidoc rm" not in err and "0:00..0:01" in err
    assert main(["frame", str(plain_mp4), "0:00..0:01"]) == 0


def test_a_printed_time_written_back_takes_the_same_frame(
    plain_mp4: Path, vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """打印出的时间原样写回，取到的是同一帧：30 帧/秒的帧不落在 10 毫秒上，不能截掉。"""
    assert main(["browse", str(plain_mp4)]) == 0
    assert main(["frame", str(plain_mp4), "0:00"]) == 0
    desc, path = _taken(capsys.readouterr().out)["0:00"]
    assert desc == "0:00.967"  # 第 0 秒的最后一帧：第 29 帧，29/30 秒
    assert main(["frame", str(plain_mp4), desc]) == 0
    assert _taken(capsys.readouterr().out)[desc][1] == path


def test_spans_take_every_frame_or_spread_thirty_evenly(
    plain_mp4: Path, vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["frame", str(plain_mp4), "0:00..0:02", "0:00.5..0:00.8"]) == 0
    taken = _taken(capsys.readouterr().out)
    desc, path = taken["0:00..0:02"]
    assert desc == "0:00.00 至 0:01.967，共 60 帧，均匀取 30 帧"
    assert path.name == "r00000000-00001967.jpg"  # 按取到的首尾两帧命名
    w, h = Image.open(path).size
    assert max(w, h) <= LIMITS.max_edge and w * h <= LIMITS.max_pixels
    desc, _ = taken["0:00.5..0:00.8"]
    assert desc == "0:00.50 至 0:00.767，共 9 帧，全取"


@pytest.fixture
def rotated(make_video: MakeVideo, tmp_path: Path) -> tuple[Path, Path]:
    """存成 320×180、带 90° 旋转信息的视频，和 ffmpeg 转正后的最后一帧（180×320）。"""
    base = make_video(
        "base.mp4", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=10:duration=1",
        "-c:v", "libx264", "-pix_fmt", "yuv420p",
    )  # fmt: skip
    video = make_video("rot.mp4", "-display_rotation", "90", "-i", str(base), "-c", "copy")
    upright = tmp_path / "upright.png"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(video), "-vf", "select=eq(n\\,9)", "-frames:v", "1",
         str(upright)],
        check=True,
    )  # fmt: skip
    return video, upright


def test_rotated_video_frames_come_out_upright(
    rotated: tuple[Path, Path], vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    video, upright = rotated
    assert main(["frame", str(video), "0:00.9"]) == 0
    _, path = _taken(capsys.readouterr().out)["0:00.9"]
    assert Image.open(path).size == (180, 320)
    assert np.abs(_pixels(path) - _pixels(upright)).mean() < 4


def test_crop_takes_that_part_of_the_full_size_frame(
    plain_mp4: Path, vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """裁的是原画面：单帧按原尺寸裁出，和没裁的那张对应的一块一样，也不覆盖它。"""
    assert main(["frame", str(plain_mp4), "0:00.9"]) == 0
    _, whole = _taken(capsys.readouterr().out)["0:00.9"]
    assert main(["frame", str(plain_mp4), "0:00.9", "--crop", "0.25,0.5,0.75,1"]) == 0
    desc, part = _taken(capsys.readouterr().out)["0:00.9"]
    assert desc == "0:00.90，裁 (80,120)–(240,240)，160×120 像素"
    assert part.name == "t00000900_c80-120-240-240.jpg"
    assert whole.exists()
    assert Image.open(part).size == (160, 120)
    assert np.abs(_pixels(part) - _decoded(plain_mp4, 27)[120:240, 80:240]).mean() < 4


def test_crop_is_measured_on_the_upright_frame(
    rotated: tuple[Path, Path], vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """agent 在缩略图上看位置，缩略图是转正的：比例按转正后的画面算。"""
    video, upright = rotated
    assert main(["frame", str(video), "0:00.9", "--crop", "0,0,1,0.5"]) == 0
    _, path = _taken(capsys.readouterr().out)["0:00.9"]
    assert Image.open(path).size == (180, 160)
    assert np.abs(_pixels(path) - _pixels(upright)[:160]).mean() < 4


def test_a_cropped_span_is_laid_out_by_the_part(
    plain_mp4: Path, vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["frame", str(plain_mp4), "0:00..0:01", "--crop", "0,0,0.25,1"]) == 0
    desc, path = _taken(capsys.readouterr().out)["0:00..0:01"]
    assert desc == "0:00.00 至 0:00.967，共 30 帧，全取，裁 (0,0)–(80,240)，80×240 像素"
    assert path.name == "r00000000-00000967_c0-0-80-240.jpg"
    # 格子按裁出来的那块排（高宽比 3），不按整幅画面（3:4）
    layout = fit(30, 240 / 80, LIMITS, label_h=draw.label_height(1))
    assert Image.open(path).size == (layout.width, layout.height)


def test_cells_are_set_apart_so_split_screen_lines_are_not_read_as_cell_edges(
    make_video: MakeVideo, vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """分屏、拼贴的片子画面里本身就有分隔线：格与格之间横竖都隔着一道背景色，格子的边界才认得
    出来（第一轮横评里，四宫格的片子一行 6 帧被读成了 12 列）。"""
    white = make_video(
        "white.mp4", "-f", "lavfi", "-i", "color=white:size=320x240:rate=30:duration=1",
        "-c:v", "libx264", "-pix_fmt", "yuv420p",
    )  # fmt: skip
    assert main(["frame", str(white), "0:00..0:01"]) == 0
    _, path = _taken(capsys.readouterr().out)["0:00..0:01"]
    layout = fit(30, 240 / 320, LIMITS, label_h=draw.label_height(1))
    sheet = _pixels(path)
    assert sheet.shape[:2] == (layout.height, layout.width)
    origins = positions(layout, 30)
    (x0, y0), (x1, _), (_, y1) = origins[0], origins[1], origins[layout.cols]
    top, bottom = y0 + layout.label_h, y0 + layout.cell_h
    assert sheet[top:bottom, x0 : x0 + layout.cell_w].mean() > 240  # 格子里是白的画面
    between_columns = sheet[top:bottom, x0 + layout.cell_w : x1]
    between_rows = sheet[bottom:y1, x0 : x0 + layout.cell_w]
    assert between_columns.size and between_columns.mean() < 80
    assert between_rows.size and between_rows.mean() < 80


@pytest.mark.parametrize("crop", ["0.5,0.2,0.4,0.9", "0,0,1", "0,0,1,2"])
def test_unreadable_crops_fail_before_any_work(
    plain_mp4: Path, vidoc_home: Path, capsys: pytest.CaptureFixture[str], crop: str
) -> None:
    assert main(["frame", str(plain_mp4), "0:01", "--crop", crop]) == 2
    assert "--crop" in capsys.readouterr().err
    assert not (vidoc_home / "videos").exists()


def test_sheet_puts_the_single_frames_into_one_image(
    plain_mp4: Path, vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """散在各处的几个时刻一次看完：按写的顺序拼成一张；一段时间照旧各成一张。"""
    assert main(["browse", str(plain_mp4)]) == 0
    args = ["frame", str(plain_mp4), "0:00.5", "0:01", "0:02.25", "0:00..0:01", "--sheet"]
    for _ in range(2):  # 同样一组时刻再取一次，覆盖同一个文件
        assert main(args) == 0
    taken = _taken(capsys.readouterr().out)
    desc, path = taken["0:00.5 0:01 0:02.25"]
    assert desc == "拼成一张，3 格：0:00.50、0:01.967、0:02.233"
    assert re.fullmatch(r"g00000500-00002233-[0-9a-f]{8}\.jpg", path.name)
    assert "0:00..0:01" in taken
    detail = only_video(vidoc_home) / "detail"
    assert sorted(p.name[0] for p in detail.iterdir()) == ["g", "r"]  # 单帧没有各存一张
    layout = fit(3, 240 / 320, LIMITS, max_cell_w=320, label_h=draw.label_height(2))
    assert layout.cell_w == 320  # 格子不放大到超过原尺寸
    sheet = _pixels(path)
    assert sheet.shape[:2] == (layout.height, layout.width)
    for (x, y), index in zip(positions(layout, 3), (15, 59, 67), strict=True):
        cell = sheet[y + layout.label_h : y + layout.cell_h, x : x + layout.cell_w]
        assert np.abs(cell - _decoded(plain_mp4, index)).mean() < 4


def test_a_cropped_sheet_keeps_cells_at_the_cropped_size(
    plain_mp4: Path, vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["browse", str(plain_mp4)]) == 0
    args = ["frame", str(plain_mp4), "0:00.5", "0:01", "--sheet", "--crop", "0.25,0.5,0.75,1"]
    assert main(args) == 0
    desc, path = _taken(capsys.readouterr().out)["0:00.5 0:01"]
    assert desc == "拼成一张，2 格：0:00.50、0:01.967，裁 (80,120)–(240,240)，160×120 像素"
    assert path.name.endswith("_c80-120-240-240.jpg")
    layout = fit(2, 120 / 160, LIMITS, max_cell_w=160, label_h=draw.label_height(2))
    assert Image.open(path).size == (layout.width, layout.height)
    assert layout.cell_w == 160


@pytest.mark.parametrize(
    ("what", "reason"),
    [(["0:00..0:01"], "没有单帧"), ([f"0:00.{i:02d}" for i in range(31)], "最多 30 格")],
)
def test_sheets_are_checked_before_any_work(
    plain_mp4: Path,
    vidoc_home: Path,
    capsys: pytest.CaptureFixture[str],
    what: list[str],
    reason: str,
) -> None:
    assert main(["frame", str(plain_mp4), *what, "--sheet"]) == 2
    assert reason in capsys.readouterr().err
    assert not (vidoc_home / "videos").exists()


def test_unreadable_specs_fail_before_any_work(
    plain_mp4: Path, vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["frame", str(plain_mp4), "0:01", "17.5"]) == 2
    err = capsys.readouterr().err
    assert "17.5" in err and "0:05-2" in err
    assert not (vidoc_home / "videos").exists()  # 写法不对就不处理视频


@pytest.mark.parametrize(
    ("spec", "reason"),
    [("0:05", "只有 0:00 到 0:02"), ("0:02.5..0:04", "超过视频时长"), ("0:00-99", "断点")],
)
def test_specs_outside_the_video_take_nothing(
    plain_mp4: Path, vidoc_home: Path, capsys: pytest.CaptureFixture[str], spec: str, reason: str
) -> None:
    assert main(["browse", str(plain_mp4)]) == 0
    assert main(["frame", str(plain_mp4), "0:01", spec]) == 2
    assert reason in capsys.readouterr().err
    assert not (only_video(vidoc_home) / "detail").exists()  # 有一个不对，就一个都不取


def test_frame_keeps_products_made_with_another_budget(
    plain_mp4: Path, vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """补充格要和 agent 读过的地图一致：处理过的视频不按默认设置重算。预算放大到没有断点，补充格就
    没有（按默认预算重算就会有）。"""
    assert main(["browse", str(plain_mp4), "--budget", "50000"]) == 0
    state = only_video(vidoc_home) / ".state"
    before = {p: p.read_bytes() for p in state.rglob("*") if p.is_file()}
    assert main(["frame", str(plain_mp4), "0:00-1"]) == 2
    assert "这一秒没有断点" in capsys.readouterr().err
    after = {p: p.read_bytes() for p in state.rglob("*") if p.is_file()}
    assert {p: b for p, b in after.items() if "views" not in p.parts} == before


def test_spans_are_the_same_with_or_without_the_recorded_frame_times(
    plain_mp4: Path, vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """一段时间里有哪些帧：没跑过逐秒浏览当场拆包，跑过就用它逐帧记下的时间，是同一个数，取出的
    是同一张图。旧版留下的、没有逐帧时间的产物也照样能取。"""
    args = ["frame", str(plain_mp4), "0:00.4..0:02.6"]
    assert main(args) == 0
    work = only_video(vidoc_home)
    unbrowsed = _taken(capsys.readouterr().out)["0:00.4..0:02.6"]
    first = unbrowsed[1].read_bytes()
    assert main(["browse", str(plain_mp4)]) == 0
    assert main(args) == 0
    browsed = _taken(capsys.readouterr().out)["0:00.4..0:02.6"]
    assert browsed == unbrowsed and browsed[1].read_bytes() == first
    (work / ".state" / "info.json").unlink()
    assert main(args) == 0
    assert _taken(capsys.readouterr().out)["0:00.4..0:02.6"] == unbrowsed


def test_taking_the_same_thing_again_does_not_pile_up(plain_mp4: Path, vidoc_home: Path) -> None:
    assert main(["browse", str(plain_mp4)]) == 0
    for _ in range(2):
        assert main(["frame", str(plain_mp4), "0:01", "0:01.0", "0:00..0:01"]) == 0
    detail = only_video(vidoc_home) / "detail"
    assert sorted(p.name for p in detail.iterdir()) == [
        "r00000000-00000967.jpg",
        "t00001000.jpg",
        "t00001967.jpg",
    ]


def test_the_same_frames_are_returned_without_decoding_until_vidoc_changes(
    plain_mp4: Path,
    vidoc_home: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """名字是取到的帧：写法不同、取到的帧一样就是同一个文件，直接返回、不再解码；拼成一张的格子上
    标着写法，标的不同就是另一张。vidoc 变了（画法可能变了）就原地重画。"""
    decoded: list[list[int]] = []
    shown_at = video.shown_at

    def counting(path, stream, targets, convert):  # type: ignore[no-untyped-def]
        decoded.append(list(targets))
        return shown_at(path, stream, targets, convert)

    monkeypatch.setattr(video, "shown_at", counting)
    assert main(["frame", str(plain_mp4), "0:00.5..0:00.99", "0:00.9", "0:01.0", "--sheet"]) == 0
    first = _taken(capsys.readouterr().out)
    assert len(decoded) == 2
    assert main(["frame", str(plain_mp4), "0:00.51..0:01.00", "0:00.90", "0:01.00", "--sheet"]) == 0
    again = _taken(capsys.readouterr().out)
    assert len(decoded) == 2, "取到的帧、格子上标的都一样，不再解码"
    assert again["0:00.51..0:01.00"] == first["0:00.5..0:00.99"]
    assert again["0:00.90 0:01.00"] == first["0:00.9 0:01.0"]
    assert first["0:00.5..0:00.99"][1].name == "r00000500-00000967.jpg"
    assert main(["frame", str(plain_mp4), "0:00.91", "0:01.01", "--sheet"]) == 0
    relabeled = _taken(capsys.readouterr().out)["0:00.91 0:01.01"]
    assert relabeled[0] == first["0:00.9 0:01.0"][0], "取到的是同样的帧"
    assert relabeled[1] != first["0:00.9 0:01.0"][1], "格子上标的写法不同，是另一张图"
    assert len(decoded) == 3

    monkeypatch.setattr(pipeline, "code_fingerprint", lambda: "vidoc 更新过")
    assert main(["frame", str(plain_mp4), "0:00.5..0:00.99"]) == 0
    assert len(decoded) == 4
    (only_video(vidoc_home) / "detail" / "r00000500-00000967.jpg").unlink()
    assert main(["frame", str(plain_mp4), "0:00.5..0:00.99"]) == 0
    assert len(decoded) == 5, "删了就重画"


def test_map_names_the_original_video_and_points_to_the_guide(
    make_video: MakeVideo, vidoc_home: Path
) -> None:
    """取帧要原视频的路径；怎么取写在 skill 里，地图只指过去。"""
    path = make_video(
        "my clip.mp4", "-f", "lavfi", "-i", "testsrc2=size=160x120:rate=10:duration=1"
    )
    assert main(["browse", str(path)]) == 0
    readme = (only_video(vidoc_home) / "README.md").read_text(encoding="utf-8")
    assert f"原视频：`{path.resolve()}`" in readme
    assert f"读法见 `{vidoc_home / 'skill' / 'SKILL.md'}`" in readme
    assert "vidoc frame" not in readme
