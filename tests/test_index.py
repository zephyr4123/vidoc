"""地图是这个视频目录的目录：每条命令结束时按实际有的重写；命令输出的末尾和它同一份清单。"""

import json
from pathlib import Path

import pytest

from tests.conftest import only_video
from vidoc import pipeline
from vidoc.cli import main


def test_the_map_lists_what_each_command_left(
    plain_mp4: Path, vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """不跑逐秒浏览也有地图：取过的细节、转写、声音图表都列在已有里，没有的写在还没有里。"""
    assert main(["frame", str(plain_mp4), "0:01.5"]) == 0
    work = only_video(vidoc_home)
    readme = (work / "README.md").read_text(encoding="utf-8")
    assert "\n- 细节：`detail/` 里 1 张，" in readme
    assert "\n- 逐秒浏览 vidoc browse（不到 10 秒）：整片每一秒的画面和变化" in readme
    assert "## 逐秒" not in readme
    assert main(["speech", str(plain_mp4)]) == 0
    readme = (work / "README.md").read_text(encoding="utf-8")
    assert "\n- 转写：`speech/whisper.md`（whisper.cpp " in readme
    assert "声音图表叠的转写" not in readme  # 还没有声音图表
    assert main(["audio", str(plain_mp4)]) == 0
    readme = (work / "README.md").read_text(encoding="utf-8")
    assert "\n- 声音图表叠的转写：`speech/whisper.md`\n" in readme
    assert "\n- 声音图表：每分钟一张图和一张逐秒表，共 1 分钟（`audio/m0000.png` 起，" in readme
    assert "vidoc speech（" not in readme and "vidoc audio（" not in readme
    assert main(["browse", str(plain_mp4)]) == 0
    readme = (work / "README.md").read_text(encoding="utf-8")
    assert "## 还没有" not in readme and "\n## 逐秒\n" in readme


def test_only_the_first_command_on_a_video_shows_every_layer(
    plain_mp4: Path, vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """第一次碰这个视频：概况、已有、还没有和代价、地图在哪。之后单纯取帧只有结果和用时。"""
    assert main(["frame", str(plain_mp4), "0:01.5"]) == 0
    first = capsys.readouterr().out.splitlines()
    readme = only_video(vidoc_home) / "README.md"
    assert first[1].startswith("用时 ") and first[1].endswith(" 秒")
    assert first[2:] == [
        "视频：0:03.00 · 320×240 横屏 · 30 帧/秒 · 音轨 1 条 · 没有内嵌字幕",
        "  已有：基本信息、细节 1 张",
        "  还没有：逐秒浏览 vidoc browse（不到 10 秒）；声音图表 vidoc audio（不到 10 秒）；"
        "转写 vidoc speech（whisper 本地不到 10 秒 · 豆包云端不到 10 秒，音频要上传）",
        f"  地图：{readme}",
    ]
    assert main(["frame", str(plain_mp4), "0:02.0"]) == 0
    again = capsys.readouterr().out.splitlines()
    assert len(again) == 2 and again[1].startswith("用时 ")


def test_a_command_that_stopped_after_reading_the_file_still_counts_as_the_first(
    plain_mp4: Path, vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """第一条命令读完文件就停下了（云端引擎没放密钥）：概况还没给过，下一条命令照第一次给。"""
    assert main(["speech", str(plain_mp4), "--engine", "doubao"]) == 4
    capsys.readouterr()
    assert main(["frame", str(plain_mp4), "0:01.5"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert any(line.startswith("视频：") for line in out), out


def test_browse_names_the_map_once(
    plain_mp4: Path, vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """逐秒浏览的结果就在地图里：地图在哪写一次，第一次碰这个视频时写在概况那一块里。"""
    for _ in range(2):
        assert main(["browse", str(plain_mp4)]) == 0
        out = capsys.readouterr().out
        assert out.count("地图：") == 1 and "产物目录" not in out, out


def test_a_record_left_by_an_older_vidoc_does_not_stop_other_commands(
    plain_mp4: Path,
    vidoc_home: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """vidoc 升级后某一层的记录格式旧了：别的命令照常做；地图、vidoc info、第一次的概况、vidoc list
    都从同一份清单说它是读不了的旧版记录（不算已有，也不算还没有），不另打日志；那一层再跑就好。"""
    assert main(["audio", str(plain_mp4)]) == 0
    work = only_video(vidoc_home)
    (work / ".state" / "audio.json").write_text(json.dumps({"version": 1}), encoding="utf-8")
    (work / "README.md").unlink()  # 旧版留下的目录：没有现在这样的地图
    monkeypatch.setattr(pipeline, "code_fingerprint", lambda: "升级后的 vidoc")
    capsys.readouterr()
    stale = "读不了的旧版记录：声音图表（vidoc audio 再跑一次时按新版重写）"

    assert main(["frame", str(plain_mp4), "0:01.5"]) == 0
    out, err = capsys.readouterr()
    assert f"\n  {stale}\n" in out and "新视频" not in out
    assert "\n视频：0:03.00 · 320×240" in out
    assert err == ""
    readme = (work / "README.md").read_text(encoding="utf-8")
    had = readme.split("## 已有")[1].split("\n## ")[0]
    assert "- 声音图表" not in had  # 不算已有
    assert "\n## 读不了的旧版记录\n\n- 声音图表（vidoc audio 再跑一次时按新版重写）\n" in readme
    assert "vidoc audio（" not in readme  # 不算还没有

    assert main(["info", str(plain_mp4)]) == 0
    out, err = capsys.readouterr()
    assert f"\n{stale}\n" in out and err == ""
    assert main(["list"]) == 0
    out, err = capsys.readouterr()
    assert f" · {stale} · 占用 " in out and err == ""

    assert main(["audio", str(plain_mp4)]) == 0
    assert "旧版" not in (work / "README.md").read_text(encoding="utf-8")


def test_list_says_what_each_video_has(
    plain_mp4: Path, vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """没跑逐秒浏览的视频不算没做完：列出已有的。list 只读，不重写地图。"""
    assert main(["audio", str(plain_mp4)]) == 0
    readme = only_video(vidoc_home) / "README.md"
    readme.unlink()
    capsys.readouterr()
    assert main(["list"]) == 0
    out = capsys.readouterr().out
    assert f"\n  原视频：{plain_mp4}\n  0:03.00 · 已有：基本信息、声音图表 · 占用 " in out
    assert "未完成" not in out and "地图" not in out
    assert not readme.exists()
