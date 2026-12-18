"""端到端：~/.vidoc/ 里的产物怎么查、怎么删。"""

import json
import shutil
from pathlib import Path

import pytest

from tests.conftest import FakeWhisper, only_video, put_key
from vidoc import pipeline
from vidoc.cli import main


def test_browse_puts_everything_under_vidoc_home_and_nothing_in_cwd(
    plain_mp4: Path, vidoc_home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    cwd = tmp_path / "some-project"
    cwd.mkdir()
    monkeypatch.chdir(cwd)
    assert main(["browse", str(plain_mp4)]) == 0
    assert list(cwd.iterdir()) == []
    assert sorted(p.name for p in vidoc_home.iterdir()) == ["videos"]
    work = only_video(vidoc_home)
    assert work.name.startswith("plain-")
    assert str(work / "README.md") in capsys.readouterr().out


def test_renamed_copy_reuses_the_same_video_dir(plain_mp4: Path, vidoc_home: Path) -> None:
    assert main(["browse", str(plain_mp4)]) == 0
    work = only_video(vidoc_home)
    copy = shutil.copy(plain_mp4, plain_mp4.with_name("改名了.mp4"))
    assert main(["browse", str(copy)]) == 0
    assert only_video(vidoc_home) == work


def test_list_shows_each_video_with_its_map(
    plain_mp4: Path, vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["browse", str(plain_mp4)]) == 0
    work = only_video(vidoc_home)
    capsys.readouterr()
    assert main(["list"]) == 0
    out = capsys.readouterr().out
    assert work.name in out
    assert str(plain_mp4) in out
    assert "0:03.00" in out
    assert "token" not in out, "token 随模型而变，只在评测里出现"
    assert str(work / "README.md") in out


def test_list_says_an_old_source_record_is_rewritten_by_running_on_the_video(
    plain_mp4: Path, vidoc_home: Path, fake_whisper: FakeWhisper,
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    """取材的记录是旧版 vidoc 留下的：list 读不出原视频和片长，说在原视频上跑一条命令就按新版
    重写，不叫人 vidoc rm（会把付过费的转写一起删掉）。重写之后转写照样沿用。"""
    assert main(["speech", str(plain_mp4)]) == 0
    work = only_video(vidoc_home)
    (work / ".state" / "source.json").write_text(json.dumps({"version": 1}), encoding="utf-8")
    monkeypatch.setattr(pipeline, "code_fingerprint", lambda: "升级后的 vidoc")
    capsys.readouterr()
    assert main(["list"]) == 0
    out = capsys.readouterr().out
    assert "读不了的旧版记录：基本信息" in out and "vidoc info" in out and "vidoc rm" not in out
    assert main(["info", str(plain_mp4)]) == 0
    assert "已有：基本信息、转写 1 份" in capsys.readouterr().out.splitlines()
    assert main(["speech", str(plain_mp4)]) == 0
    assert fake_whisper.recognized == 1


def test_list_on_empty_home_says_so_and_creates_nothing(
    vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["list"]) == 0
    assert "还没有处理过视频" in capsys.readouterr().out
    assert not vidoc_home.exists()


def test_rm_removes_named_video_and_refuses_unknown_names(
    plain_mp4: Path, vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["browse", str(plain_mp4)]) == 0
    work = only_video(vidoc_home)
    assert main(["rm", "没有这个", work.name]) == 1
    assert work.exists(), "有一个名字不对就一个都不删"
    assert work.name in capsys.readouterr().err
    assert main(["rm", work.name]) == 0
    assert not work.exists()
    assert main(["rm", "../.."]) == 1


def test_rm_also_takes_the_video_path(
    plain_mp4: Path, vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """和 info、frame、browse 一样直接给原视频：按内容指纹找产物，改了名、挪了位置也认得。"""
    assert main(["browse", str(plain_mp4)]) == 0
    work = only_video(vidoc_home)
    never = plain_mp4.with_name("没处理过.mp4")
    never.write_bytes(b"not processed")
    capsys.readouterr()
    assert main(["rm", str(never), str(plain_mp4)]) == 1
    assert work.exists(), "有一个没有产物就一个都不删"
    assert str(never) in capsys.readouterr().err
    copy = shutil.copy(plain_mp4, plain_mp4.with_name("改名了.mp4"))
    assert main(["rm", str(copy), work.name]) == 0
    assert not work.exists()
    assert capsys.readouterr().out.count("已删除") == 1, "路径和名字指向同一个，只删一次"


def test_clean_needs_yes(
    plain_mp4: Path, vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["browse", str(plain_mp4)]) == 0
    work = only_video(vidoc_home)
    capsys.readouterr()
    assert main(["clean"]) == 1
    assert work.exists()
    assert work.name in capsys.readouterr().out
    assert main(["clean", "--yes"]) == 0
    assert list((vidoc_home / "videos").iterdir()) == []


def test_clearing_products_never_touches_the_keys(plain_mp4: Path, vidoc_home: Path) -> None:
    """密钥和产物都在 ~/.vidoc/ 里：清产物（rm、clean）不能把密钥一起删了。"""
    key = put_key(vidoc_home / "keys")
    assert main(["browse", str(plain_mp4)]) == 0
    assert main(["rm", only_video(vidoc_home).name]) == 0
    assert main(["browse", str(plain_mp4)]) == 0
    assert main(["clean", "--yes"]) == 0
    assert key.read_text(encoding="utf-8") == "VOLC_SPEECH_API_KEY=test-key-123\n"
    assert key.stat().st_mode & 0o777 == 0o600


def test_bad_input_leaves_no_video_dir(
    tmp_path: Path, vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    bad = tmp_path / "x.mp4"
    bad.write_text("不是视频")
    assert main(["browse", str(bad)]) == 2
    assert "不是 FFmpeg 能读的视频或音频文件" in capsys.readouterr().err
    assert list((vidoc_home / "videos").iterdir()) == []
    assert main(["browse", str(tmp_path / "没有这个文件.mp4")]) == 2
    assert "找不到" in capsys.readouterr().err
