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


def _internal(work: Path, name: str) -> dict:  # type: ignore[type-arg]
    return _read(work / ".vidoc" / name)


def _decoded(video: Path, index: int) -> Image.Image:
    """原视频解码顺序的第 index 帧，用来核对格子里画的是不是它。"""
    with av.open(str(video)) as c:
        for i, frame in enumerate(c.decode(video=0)):
            if i == index:
                return frame.to_image()
    raise AssertionError(f"原视频没有第 {index} 帧")


def _crop(work: Path, sheet: dict, cell: dict) -> Image.Image:  # type: ignore[type-arg]
    image = Image.open(work / sheet["file"]).convert("RGB")
    return image.crop((cell["x"], cell["y"], cell["x"] + cell["w"], cell["y"] + cell["h"]))


def test_flash_becomes_a_break_of_its_second_and_replays(flash_mp4: Path, tmp_path: Path) -> None:
    work = tmp_path / "work"
    assert main(["replay", str(flash_mp4), "--workdir", str(work)]) == 0

    frames = _internal(work, "frames.json")
    assert [s["id"] for s in frames["seconds"]] == ["0:00", "0:01", "0:02", "0:03"]
    breaks = {s["id"]: s["breaks"] for s in frames["seconds"]}
    assert breaks["0:01"], "闪屏那一秒应当有断点"
    first = breaks["0:01"][0]
    assert first["id"] == "0:01-1"
    assert 1400 <= first["ms"] < 1600
    assert breaks["0:02"] == [] and breaks["0:03"] == []

    sheets = _internal(work, "sheets.json")
    assert [s["file"] for s in sheets["main"]] == ["main/m0000-p1.jpg"]
    assert [c["id"] for c in sheets["main"][0]["cells"]] == ["0:00", "0:01", "0:02", "0:03"]
    assert [(s["file"], s["second"]) for s in sheets["extra"]] == [("extra/m0000/s01.jpg", "0:01")]
    extra = sheets["extra"][0]
    cell = extra["cells"][0]
    assert cell["id"] == "0:01-1"
    flash = np.asarray(_crop(work, extra, cell))
    assert flash.std() > 30, "补充图里的断点格应当是彩色图案，不是灰底"

    report = _read(work / "replay" / "report.json")
    assert report["frame_count"] == 120
    with av.open(str(work / "replay" / "compare.mp4")) as c:
        assert sum(1 for _ in c.decode(video=0)) == 120


def test_workdir_holds_only_the_map_the_sheets_and_internals(
    flash_mp4: Path, tmp_path: Path
) -> None:
    """最上层只有给 AI 的东西：地图、主线图、补充图；程序自用的都在 .vidoc/，不存帧原图。"""
    work = tmp_path / "work"
    assert main(["prepare", str(flash_mp4), "--workdir", str(work)]) == 0
    assert sorted(p.name for p in work.iterdir()) == [".vidoc", "README.md", "extra", "main"]
    internal = sorted(p.name for p in (work / ".vidoc").iterdir())
    assert internal == ["frames.json", "sheets.json", "source.json", "stamps"]
    assert sorted(p.name for p in (work / "main").iterdir()) == ["m0000-p1.jpg"]
    assert sorted(str(p.relative_to(work)) for p in (work / "extra").rglob("*.jpg")) == [
        "extra/m0000/s01.jpg"
    ]

    readme = (work / "README.md").read_text(encoding="utf-8")
    n = len(_internal(work, "frames.json")["seconds"][1]["breaks"])
    assert "main/m0000-p1.jpg" in readme
    assert "extra/m0000/" in readme
    assert f"0:01 +{n}" in readme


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
    sheets = _internal(work, "sheets.json")
    mains = sheets["main"]
    assert [(s["file"], s["page"]) for s in mains] == [
        ("main/m0000-p1.jpg", 1),
        ("main/m0000-p2.jpg", 2),
    ]
    assert [c["id"] for s in mains for c in s["cells"]] == [f"0:{i:02d}" for i in range(20)]
    assert {c["w"] for s in mains for c in s["cells"]} == {200}
    for s in sheets["main"] + sheets["extra"]:
        assert max(s["width"], s["height"]) <= sheets["max_edge"]
        assert s["width"] * s["height"] <= sheets["max_pixels"]


def test_cells_show_their_frames_and_labels_do_not_cover_them(
    plain_mp4: Path, tmp_path: Path
) -> None:
    """格子里记的画面区域，必须就是原视频那一帧缩小后的样子：帧号对得上，编号标签也没压在画面上。

    只比亮度：彩色测试图的色度在 JPEG 下误差本来就大，白字黑底的标签主要体现在亮度上。
    """
    work = tmp_path / "work"
    assert main(["prepare", str(plain_mp4), "--workdir", str(work)]) == 0
    sheets = _internal(work, "sheets.json")
    for sheet in sheets["main"] + sheets["extra"]:
        for c in sheet["cells"]:
            shown = _crop(work, sheet, c).convert("L")
            frame = _decoded(plain_mp4, c["frame"]).convert("L")
            expected = frame.resize((c["w"], c["h"]), Image.Resampling.LANCZOS)
            diff = np.abs(np.asarray(shown, np.int16) - np.asarray(expected, np.int16))
            assert np.percentile(diff, 99) < 40, f"{sheet['file']} {c['id']} 的画面不对"


def test_rerun_skips_unchanged_steps_and_budget_reruns_frames(
    flash_mp4: Path, tmp_path: Path
) -> None:
    work = tmp_path / "work"
    assert main(["prepare", str(flash_mp4), "--workdir", str(work)]) == 0
    outputs = (".vidoc/source.json", ".vidoc/frames.json", ".vidoc/sheets.json", "README.md")
    mtimes = {f: (work / f).stat().st_mtime_ns for f in outputs}

    assert main(["prepare", str(flash_mp4), "--workdir", str(work)]) == 0
    assert {f: (work / f).stat().st_mtime_ns for f in outputs} == mtimes

    assert main(["prepare", str(flash_mp4), "--workdir", str(work), "--budget", "999999"]) == 0
    after = {f: (work / f).stat().st_mtime_ns for f in outputs}
    assert after[".vidoc/source.json"] == mtimes[".vidoc/source.json"]
    assert all(after[f] != mtimes[f] for f in outputs[1:])
    assert all(s["breaks"] == [] for s in _internal(work, "frames.json")["seconds"])
    assert not (work / "extra").exists() or not any((work / "extra").rglob("*.jpg")), (
        "没有断点就不该留下上一次的补充图"
    )


def test_code_change_reruns_every_step(
    flash_mp4: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """实现名没变、代码变了，也必须重跑：否则改完代码看到的还是旧产物。"""
    work = tmp_path / "work"
    assert main(["prepare", str(flash_mp4), "--workdir", str(work)]) == 0
    outputs = (".vidoc/source.json", ".vidoc/frames.json", ".vidoc/sheets.json", "README.md")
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
    frames = _internal(work, "frames.json")
    assert (frames["width"], frames["height"]) == (180, 320)
    sheet = _internal(work, "sheets.json")["main"][0]
    cell = sheet["cells"][-1]
    assert cell["frame"] == 9
    ours = np.asarray(_crop(work, sheet, cell), dtype=np.int16)
    upright = Image.open(expected_png).convert("RGB")
    expected = np.asarray(upright.resize((cell["w"], cell["h"]), Image.Resampling.LANCZOS))
    assert np.abs(ours - expected.astype(np.int16)).mean() < 8


def test_unsupported_input_exits_with_clear_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    bad = tmp_path / "x.mp4"
    bad.write_text("不是视频")
    assert main(["prepare", str(bad), "--workdir", str(tmp_path / "w")]) == 2
    assert "不是 MP4" in capsys.readouterr().err
