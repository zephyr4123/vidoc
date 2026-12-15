"""端到端：vidoc frame 从原视频取出原尺寸画面，存进这个视频的 detail/。"""

import json
import subprocess
from pathlib import Path

import av
import numpy as np
import pytest
from PIL import Image

from tests.conftest import MakeVideo, only_video
from vidoc.cli import main
from vidoc.sheet.layout import LIMITS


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


def test_frame_prepares_a_new_video_then_takes_full_size_frames(
    plain_mp4: Path, vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["frame", str(plain_mp4), "0:01", "0:01.5"]) == 0
    work = only_video(vidoc_home)
    out = capsys.readouterr().out
    assert str(work / "README.md") in out  # 没处理过：先处理了，告诉 agent 地图在哪

    taken = _taken(out)
    second = json.loads((work / ".state/frames.json").read_text(encoding="utf-8"))["seconds"][1]
    desc, path = taken["0:01"]  # 主线格：第 1 秒的最后一帧
    assert path.parent == work / "detail" and path.is_file()
    assert Image.open(path).size == (320, 240)
    assert np.abs(_pixels(path) - _decoded(plain_mp4, second["frame"])).mean() < 4
    desc, path = taken["0:01.5"]  # 30 帧/秒：1.5 秒整正好是第 45 帧
    assert desc == "0:01.50" and path.name == "t00001500.jpg"
    assert np.abs(_pixels(path) - _decoded(plain_mp4, 45)).mean() < 4


def test_spans_take_every_frame_or_spread_thirty_evenly(
    plain_mp4: Path, vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["frame", str(plain_mp4), "0:00..0:02", "0:00.5..0:00.8"]) == 0
    taken = _taken(capsys.readouterr().out)
    desc, path = taken["0:00..0:02"]
    assert desc == "0:00.00 至 0:01.96，共 60 帧，均匀取 30 帧"
    assert path.name == "r00000000-00002000.jpg"
    w, h = Image.open(path).size
    assert max(w, h) <= LIMITS.max_edge and w * h <= LIMITS.max_pixels
    desc, _ = taken["0:00.5..0:00.8"]
    assert desc == "0:00.50 至 0:00.76，共 9 帧，全取"


def test_rotated_video_frames_come_out_upright(
    make_video: MakeVideo, vidoc_home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    base = make_video(
        "base.mp4", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=10:duration=1",
        "-c:v", "libx264", "-pix_fmt", "yuv420p",
    )  # fmt: skip
    rotated = make_video("rot.mp4", "-display_rotation", "90", "-i", str(base), "-c", "copy")
    expected = tmp_path / "upright.png"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(rotated), "-vf", "select=eq(n\\,9)", "-frames:v", "1",
         str(expected)],
        check=True,
    )  # fmt: skip
    assert main(["frame", str(rotated), "0:00.9"]) == 0
    _, path = _taken(capsys.readouterr().out)["0:00.9"]
    assert Image.open(path).size == (180, 320)
    assert np.abs(_pixels(path) - _pixels(expected)).mean() < 4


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
    assert main(["frame", str(plain_mp4), "0:01", spec]) == 2
    assert reason in capsys.readouterr().err
    assert not (only_video(vidoc_home) / "detail").exists()  # 有一个不对，就一个都不取


def test_frame_keeps_products_made_with_another_budget(plain_mp4: Path, vidoc_home: Path) -> None:
    """格子编号要和 agent 读过的地图一致：处理过的视频不按默认设置重算。"""
    assert main(["prepare", str(plain_mp4), "--budget", "50000"]) == 0
    state = only_video(vidoc_home) / ".state"
    before = {p: p.read_bytes() for p in state.rglob("*") if p.is_file()}
    assert main(["frame", str(plain_mp4), "0:01"]) == 0
    assert {p: p.read_bytes() for p in state.rglob("*") if p.is_file()} == before


def test_taking_the_same_thing_again_does_not_pile_up(plain_mp4: Path, vidoc_home: Path) -> None:
    for _ in range(2):
        assert main(["frame", str(plain_mp4), "0:01", "0:01.0", "0:00..0:01"]) == 0
    detail = only_video(vidoc_home) / "detail"
    assert sorted(p.name for p in detail.iterdir()) == [
        "r00000000-00001000.jpg",
        "t00001000.jpg",
        "t00001967.jpg",
    ]


def test_map_names_the_original_video_and_points_to_the_guide(
    make_video: MakeVideo, vidoc_home: Path
) -> None:
    """取帧要原视频的路径；怎么取写在 skill 里，地图只指过去。"""
    path = make_video(
        "my clip.mp4", "-f", "lavfi", "-i", "testsrc2=size=160x120:rate=10:duration=1"
    )
    assert main(["prepare", str(path)]) == 0
    readme = (only_video(vidoc_home) / "README.md").read_text(encoding="utf-8")
    assert f"原视频：`{path.resolve()}`" in readme
    assert f"读法见 `{vidoc_home / 'skill' / 'SKILL.md'}`" in readme
    assert "vidoc frame" not in readme
