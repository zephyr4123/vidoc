"""端到端：从命令行跑完整流程，核对每一步的产物。"""

import json
import re
import subprocess
import sys
from pathlib import Path

import av
import numpy as np
import pytest
from PIL import Image

from tests.conftest import MakeVideo, only_video
from vidoc import cli, pipeline
from vidoc.cli import main
from vidoc.watch.grid.contract import extra_file
from vidoc.watch.replay.core import claude_tokens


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
    return _read(work / ".state" / name)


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


def test_flash_becomes_a_break_of_its_second_and_replays(flash_mp4: Path, vidoc_home: Path) -> None:
    assert main(["replay", str(flash_mp4)]) == 0
    work = only_video(vidoc_home)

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


def test_every_frame_s_new_information_is_kept(flash_mp4: Path, vidoc_home: Path) -> None:
    """取帧逐帧量的新增信息存下来（声音图表拿它画画面变化）：画面开始变的那一帧冒尖。"""
    assert main(["browse", str(flash_mp4)]) == 0
    work = only_video(vidoc_home)
    curve = _internal(work, "info.json")
    assert len(curve["ms"]) == len(curve["info"]) == _internal(work, "frames.json")["frame_count"]
    assert curve["ms"][0] == 0 and curve["ms"] == sorted(set(curve["ms"]))
    by_ms = dict(zip(curve["ms"], curve["info"], strict=True))
    still = sorted(by_ms[ms] for ms in curve["ms"] if 100 <= ms < 1_400)
    flash = by_ms[min(ms for ms in curve["ms"] if ms >= 1_400)]
    assert flash > 10 * still[len(still) // 2]


def test_video_dir_holds_only_the_map_the_sheets_and_internals(
    flash_mp4: Path, vidoc_home: Path
) -> None:
    """最上层只有给 AI 的东西：地图、主线图、补充图；程序自用的都在 .state/，不存帧原图。"""
    assert main(["browse", str(flash_mp4)]) == 0
    work = only_video(vidoc_home)
    assert sorted(p.name for p in work.iterdir()) == [".state", "README.md", "extra", "main"]
    internal = sorted(p.name for p in (work / ".state").iterdir())
    assert internal == ["frames.json", "info.json", "sheets.json", "source.json", "stamps"]
    assert sorted(p.name for p in (work / "main").iterdir()) == ["m0000-p1.jpg"]
    assert sorted(str(p.relative_to(work)) for p in (work / "extra").rglob("*.jpg")) == [
        "extra/m0000/s01.jpg"
    ]

    readme = (work / "README.md").read_text(encoding="utf-8")
    n = len(_internal(work, "frames.json")["seconds"][1]["breaks"])
    assert "main/m0000-p1.jpg" in readme
    assert f"0:01 +{n}" in readme
    assert (work / extra_file(1)).is_file()  # 地图写秒的编号，补充图的路径按 skill 里的规则由它定


def test_token_estimates_stay_out_of_what_the_ai_reads(flash_mp4: Path, vidoc_home: Path) -> None:
    """token 是评测用的数，且随模型而变：地图和拼图结果只记张数、像素，不写 token；
    只有评测用的还原报告按 Claude 的公式估算。"""
    assert main(["replay", str(flash_mp4)]) == 0
    work = only_video(vidoc_home)
    # 只认独立的 token 一词：地图开头的本目录路径里带着测试名
    for f in ("README.md", ".state/sheets.json"):
        assert re.search(r"\btoken", (work / f).read_text(encoding="utf-8")) is None, f
    sheets = _internal(work, "sheets.json")
    pixels = [(s["width"], s["height"]) for s in sheets["main"] + sheets["extra"]]
    report = _read(work / "replay" / "report.json")
    assert report["tokens"] == sum(claude_tokens(w, h) for w, h in pixels)


def test_portrait_minute_spreads_over_pages_of_200px_cells(
    make_video: MakeVideo, vidoc_home: Path
) -> None:
    """竖屏 20 秒：一格 200 像素宽，一张图放不下 20 格，分成两张，秒的顺序接续。"""
    video = make_video(
        "tall.mp4", "-f", "lavfi", "-i", "testsrc2=size=180x320:rate=5:duration=20",
        "-c:v", "libx264", "-pix_fmt", "yuv420p",
    )  # fmt: skip
    assert main(["browse", str(video)]) == 0
    work = only_video(vidoc_home)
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
    plain_mp4: Path, vidoc_home: Path
) -> None:
    """格子里记的画面区域，必须就是原视频那一帧缩小后的样子：帧号对得上，编号标签也没压在画面上。

    只比亮度：彩色测试图的色度在 JPEG 下误差本来就大，白字黑底的标签主要体现在亮度上。
    """
    assert main(["browse", str(plain_mp4)]) == 0
    work = only_video(vidoc_home)
    sheets = _internal(work, "sheets.json")
    for sheet in sheets["main"] + sheets["extra"]:
        for c in sheet["cells"]:
            shown = _crop(work, sheet, c).convert("L")
            frame = _decoded(plain_mp4, c["frame"]).convert("L")
            expected = frame.resize((c["w"], c["h"]), Image.Resampling.LANCZOS)
            diff = np.abs(np.asarray(shown, np.int16) - np.asarray(expected, np.int16))
            assert np.percentile(diff, 99) < 40, f"{sheet['file']} {c['id']} 的画面不对"


def test_rerun_skips_unchanged_steps_and_budget_reruns_frames(
    flash_mp4: Path, vidoc_home: Path
) -> None:
    assert main(["browse", str(flash_mp4)]) == 0
    work = only_video(vidoc_home)
    outputs = (".state/source.json", ".state/frames.json", ".state/sheets.json", "README.md")
    mtimes = {f: (work / f).stat().st_mtime_ns for f in outputs}

    assert main(["browse", str(flash_mp4)]) == 0
    assert {f: (work / f).stat().st_mtime_ns for f in outputs} == mtimes

    assert main(["browse", str(flash_mp4), "--budget", "999999"]) == 0
    after = {f: (work / f).stat().st_mtime_ns for f in outputs}
    assert after[".state/source.json"] == mtimes[".state/source.json"]
    assert all(after[f] != mtimes[f] for f in outputs[1:])
    assert all(s["breaks"] == [] for s in _internal(work, "frames.json")["seconds"])
    assert not (work / "extra").exists() or not any((work / "extra").rglob("*.jpg")), (
        "没有断点就不该留下上一次的补充图"
    )


def test_code_change_reruns_every_step(
    flash_mp4: Path, vidoc_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """实现名没变、代码变了，也必须重跑：否则改完代码看到的还是旧产物。地图每条命令都按现状
    重写，内容没变就不动文件，不在这里比。"""
    assert main(["browse", str(flash_mp4)]) == 0
    work = only_video(vidoc_home)
    outputs = (".state/source.json", ".state/frames.json", ".state/sheets.json")
    mtimes = {f: (work / f).stat().st_mtime_ns for f in outputs}
    monkeypatch.setattr(pipeline, "code_fingerprint", lambda: "改过的代码")
    assert main(["browse", str(flash_mp4)]) == 0
    assert all((work / f).stat().st_mtime_ns != mtimes[f] for f in outputs)


def test_rotated_video_is_turned_upright(
    make_video: MakeVideo, vidoc_home: Path, tmp_path: Path
) -> None:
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
    assert main(["browse", str(rotated)]) == 0
    work = only_video(vidoc_home)
    frames = _internal(work, "frames.json")
    assert (frames["width"], frames["height"]) == (180, 320)
    sheet = _internal(work, "sheets.json")["main"][0]
    cell = sheet["cells"][-1]
    assert cell["frame"] == 9
    ours = np.asarray(_crop(work, sheet, cell), dtype=np.int16)
    upright = Image.open(expected_png).convert("RGB")
    expected = np.asarray(upright.resize((cell["w"], cell["h"]), Image.Resampling.LANCZOS))
    assert np.abs(ours - expected.astype(np.int16)).mean() < 8


@pytest.mark.parametrize("name", ["clip.mov", "clip.gif"])
def test_browse_takes_any_decodable_local_file(
    make_video: MakeVideo, vidoc_home: Path, name: str
) -> None:
    """iPhone 默认录 MOV、网上常见 GIF：不转格式，直接跑完全流程。"""
    path = make_video(name, "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=15:duration=2")
    assert main(["browse", str(path)]) == 0
    work = only_video(vidoc_home)
    assert (work / "main" / "m0000-p1.jpg").is_file()
    assert str(path.resolve()) in (work / "README.md").read_text(encoding="utf-8")


def test_info_reads_only_the_file_and_matches_the_map(
    flash_mp4: Path, vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """基本信息只要取材、不拆画面；地图开头的基本信息是同一份。已有的、还没有的和地图一致，
    还没有的写明要多久。"""
    assert main(["info", str(flash_mp4)]) == 0
    out = capsys.readouterr().out.splitlines()
    work = only_video(vidoc_home)
    assert out[0] == str(flash_mp4.resolve())
    assert out[1] == "0:04.00 · 320×240 横屏 · 30 帧/秒"
    assert sorted(p.name for p in work.iterdir()) == [".state", "README.md"]
    assert out[-3:] == [
        "已有：基本信息",
        "还没有：逐秒浏览 vidoc browse（不到 10 秒）",
        f"地图：{work / 'README.md'}",
    ]
    assert main(["browse", str(flash_mp4)]) == 0
    readme = (work / "README.md").read_text(encoding="utf-8").splitlines()
    assert [line for line in out[1:-3] if line not in readme] == []


def test_the_old_name_prepare_is_gone(
    flash_mp4: Path, vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """旧名 prepare 弃用过一个版本后去掉：帮助里没有它，写了按不认识的命令停下，什么都不做。各客户端
    的 skill 都链到 ~/.vidoc/skill，vidoc update 时跟着换成新的，agent 读到的已经是 browse。"""
    with pytest.raises(SystemExit) as stop:
        main(["--help"])
    assert stop.value.code == 0 and "prepare" not in capsys.readouterr().out
    with pytest.raises(SystemExit) as stop:
        main(["prepare", str(flash_mp4)])
    assert stop.value.code == 2 and not (vidoc_home / "videos").exists()


@pytest.mark.parametrize("verbose", [False, True])
def test_a_notice_without_verbose_is_just_the_sentence(verbose: bool) -> None:
    """不加 -v 只打要人知道的提醒（第一次下载模型、第一次建字体缓存），就是这句话本身；-v 时
    每一行带时间、级别和模块名，排障用。新进程里配日志，和命令行一样只配一次。"""
    said = subprocess.run(
        [sys.executable, "-c", "import logging; from vidoc import cli; "
         f"cli._logging({verbose}); logging.getLogger('vidoc.x').warning('第一次转写，先下载')"],
        capture_output=True, text=True, check=True,
    )  # fmt: skip
    if verbose:
        assert re.fullmatch(r"\S+ \S+ WARNING vidoc\.x 第一次转写，先下载\n", said.stderr)
    else:
        assert said.stderr == "第一次转写，先下载\n"


@pytest.mark.parametrize(
    "argv", [["-v", "info", "{video}"], ["info", "{video}", "-v"], ["info", "{video}"]]
)
def test_verbose_goes_before_or_after_the_command(
    flash_mp4: Path, vidoc_home: Path, monkeypatch: pytest.MonkeyPatch, argv: list[str]
) -> None:
    seen: list[bool] = []
    monkeypatch.setattr(cli, "_logging", seen.append)
    assert main([a.format(video=flash_mp4) for a in argv]) == 0
    assert seen == ["-v" in argv]
