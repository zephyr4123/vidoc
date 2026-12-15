"""端到端：从命令行跑完整流程，核对每一步的产物。"""

import json
import subprocess
from pathlib import Path

import av
import numpy as np
import pytest
from PIL import Image

from tests.conftest import MakeVideo
from vidoc import pipeline
from vidoc.cli import main


@pytest.fixture
def flash_mp4(make_video: MakeVideo) -> Path:
    """4 秒灰底，1.4~1.6 秒闪出一屏彩色图案。"""
    return make_video(
        "flash.mp4",
        "-f", "lavfi", "-i", "color=c=gray:s=320x240:r=30:d=4",
        "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=30:duration=4",
        "-filter_complex", "[0][1]overlay=enable='between(t,1.4,1.6)'",
        "-c:v", "libx264", "-pix_fmt", "yuv420p",
    )  # fmt: skip


def _read(path: Path) -> dict:  # type: ignore[type-arg]
    data: dict = json.loads(path.read_text(encoding="utf-8"))  # type: ignore[type-arg]
    return data


def test_flash_becomes_a_break_of_its_second_and_replays(flash_mp4: Path, tmp_path: Path) -> None:
    work = tmp_path / "work"
    assert main(["replay", str(flash_mp4), "--workdir", str(work)]) == 0

    frames = _read(work / "frames.json")
    assert [s["id"] for s in frames["seconds"]] == ["0:00", "0:01", "0:02", "0:03"]
    breaks = {s["id"]: s["breaks"] for s in frames["seconds"]}
    assert breaks["0:01"], "闪屏那一秒应当有断点"
    first = breaks["0:01"][0]
    assert first["id"] == "0:01-1"
    assert 1400 <= first["ms"] < 1600
    assert breaks["0:02"] == [] and breaks["0:03"] == []
    flash = np.asarray(Image.open(work / "frames" / f"f{first['frame']:07d}.jpg"))
    assert flash.std() > 30, "断点帧应当是彩色图案，不是灰底"

    sheets = _read(work / "sheets.json")
    files = {s["file"] for s in sheets["sheets"]}
    assert "m0000-p1.jpg" in files and "m0000-s01.jpg" in files
    minute = next(s for s in sheets["sheets"] if s["kind"] == "minute")
    assert [c["id"] for c in minute["cells"]] == ["0:00", "0:01", "0:02", "0:03"]

    report = _read(work / "replay" / "report.json")
    assert report["frame_count"] == 120
    with av.open(str(work / "replay" / "compare.mp4")) as c:
        assert sum(1 for _ in c.decode(video=0)) == 120


def test_portrait_minute_spreads_over_pages_of_200px_cells(
    make_video: MakeVideo, tmp_path: Path
) -> None:
    """竖屏 20 秒：一格 200 像素宽，一张图放不下 20 格，分成两张，秒的顺序接续。"""
    video = make_video(
        "tall.mp4", "-f", "lavfi", "-i", "testsrc2=size=180x320:rate=5:duration=20",
        "-c:v", "libx264", "-pix_fmt", "yuv420p",
    )  # fmt: skip
    work = tmp_path / "work"
    assert main(["prepare", str(video), "--workdir", str(work)]) == 0
    sheets = _read(work / "sheets.json")
    mains = [s for s in sheets["sheets"] if s["kind"] == "minute"]
    assert [(s["file"], s["page"]) for s in mains] == [("m0000-p1.jpg", 1), ("m0000-p2.jpg", 2)]
    assert [c["id"] for s in mains for c in s["cells"]] == [f"0:{i:02d}" for i in range(20)]
    assert {c["w"] for s in mains for c in s["cells"]} == {200}
    for s in sheets["sheets"]:
        assert max(s["width"], s["height"]) <= sheets["max_edge"]
        assert s["width"] * s["height"] <= sheets["max_pixels"]


def test_labels_do_not_cover_the_picture(plain_mp4: Path, tmp_path: Path) -> None:
    """格子里记的画面区域，必须和那一帧缩小后的样子一致：编号标签不能压在画面上。

    只比亮度：彩色测试图的色度在 JPEG 下误差本来就大，白字黑底的标签主要体现在亮度上。
    """
    work = tmp_path / "work"
    assert main(["prepare", str(plain_mp4), "--workdir", str(work)]) == 0
    for sheet in _read(work / "sheets.json")["sheets"]:
        image = Image.open(work / "sheets" / sheet["file"]).convert("L")
        for c in sheet["cells"]:
            shown = image.crop((c["x"], c["y"], c["x"] + c["w"], c["y"] + c["h"]))
            frame = Image.open(work / "frames" / f"f{c['frame']:07d}.jpg").convert("L")
            expected = frame.resize((c["w"], c["h"]), Image.Resampling.LANCZOS)
            diff = np.abs(np.asarray(shown, np.int16) - np.asarray(expected, np.int16))
            assert np.percentile(diff, 99) < 40, f"{sheet['file']} {c['id']} 的画面被遮挡"


def test_rerun_skips_unchanged_steps_and_budget_reruns_frames(
    flash_mp4: Path, tmp_path: Path
) -> None:
    work = tmp_path / "work"
    assert main(["prepare", str(flash_mp4), "--workdir", str(work)]) == 0
    mtimes = {
        f: (work / f).stat().st_mtime_ns for f in ("source.json", "frames.json", "sheets.json")
    }

    assert main(["prepare", str(flash_mp4), "--workdir", str(work)]) == 0
    assert {f: (work / f).stat().st_mtime_ns for f in mtimes} == mtimes

    assert main(["prepare", str(flash_mp4), "--workdir", str(work), "--budget", "999999"]) == 0
    assert (work / "source.json").stat().st_mtime_ns == mtimes["source.json"]
    assert (work / "frames.json").stat().st_mtime_ns != mtimes["frames.json"]
    assert (work / "sheets.json").stat().st_mtime_ns != mtimes["sheets.json"]
    assert all(s["breaks"] == [] for s in _read(work / "frames.json")["seconds"])


def test_code_change_reruns_every_step(
    flash_mp4: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """实现名没变、代码变了，也必须重跑：否则改完代码看到的还是旧产物。"""
    work = tmp_path / "work"
    assert main(["prepare", str(flash_mp4), "--workdir", str(work)]) == 0
    outputs = ("source.json", "frames.json", "sheets.json")
    mtimes = {f: (work / f).stat().st_mtime_ns for f in outputs}
    monkeypatch.setattr(pipeline, "code_fingerprint", lambda: "改过的代码")
    assert main(["prepare", str(flash_mp4), "--workdir", str(work)]) == 0
    assert all((work / f).stat().st_mtime_ns != mtimes[f] for f in outputs)


def test_rotated_video_is_turned_upright(make_video: MakeVideo, tmp_path: Path) -> None:
    base = make_video(
        "base.mp4", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=10:duration=1",
        "-c:v", "libx264", "-pix_fmt", "yuv420p",
    )  # fmt: skip
    rotated = make_video("rot.mp4", "-display_rotation", "90", "-i", str(base), "-c", "copy")
    expected_png = tmp_path / "upright.png"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(rotated), "-vf", "select=eq(n\\,9)", "-frames:v", "1",
         str(expected_png)],
        check=True,
    )  # fmt: skip
    work = tmp_path / "work"
    assert main(["prepare", str(rotated), "--workdir", str(work)]) == 0
    frames = _read(work / "frames.json")
    assert (frames["width"], frames["height"]) == (180, 320)
    last = frames["seconds"][-1]["frame"]
    ours = np.asarray(Image.open(work / "frames" / f"f{last:07d}.jpg"), dtype=np.int16)
    expected = np.asarray(Image.open(expected_png).convert("RGB"), dtype=np.int16)
    assert ours.shape == expected.shape
    assert np.abs(ours - expected).mean() < 8


def test_unsupported_input_exits_with_clear_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    bad = tmp_path / "x.mp4"
    bad.write_text("不是视频")
    assert main(["prepare", str(bad), "--workdir", str(tmp_path / "w")]) == 2
    assert "不是 MP4" in capsys.readouterr().err
