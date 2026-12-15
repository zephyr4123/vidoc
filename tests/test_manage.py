"""端到端：~/.vidoc/ 里的产物怎么查、怎么删，vidoc 自己怎么升级、卸载。"""

import shutil
import stat
from pathlib import Path

import pytest

from tests.conftest import only_video
from vidoc.cli import main


def test_prepare_puts_everything_under_vidoc_home_and_nothing_in_cwd(
    plain_mp4: Path, vidoc_home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    cwd = tmp_path / "some-project"
    cwd.mkdir()
    monkeypatch.chdir(cwd)
    assert main(["prepare", str(plain_mp4)]) == 0
    assert list(cwd.iterdir()) == []
    assert sorted(p.name for p in vidoc_home.iterdir()) == ["videos"]
    work = only_video(vidoc_home)
    assert work.name.startswith("plain-")
    assert str(work / "README.md") in capsys.readouterr().out


def test_renamed_copy_reuses_the_same_video_dir(plain_mp4: Path, vidoc_home: Path) -> None:
    assert main(["prepare", str(plain_mp4)]) == 0
    work = only_video(vidoc_home)
    copy = shutil.copy(plain_mp4, plain_mp4.with_name("改名了.mp4"))
    assert main(["prepare", str(copy)]) == 0
    assert only_video(vidoc_home) == work


def test_list_shows_each_video_with_its_map(
    plain_mp4: Path, vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["prepare", str(plain_mp4)]) == 0
    work = only_video(vidoc_home)
    capsys.readouterr()
    assert main(["list"]) == 0
    out = capsys.readouterr().out
    assert work.name in out
    assert str(plain_mp4) in out
    assert "0:03.00" in out
    assert "token" in out
    assert str(work / "README.md") in out


def test_list_on_empty_home_says_so_and_creates_nothing(
    vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["list"]) == 0
    assert "还没有处理过视频" in capsys.readouterr().out
    assert not vidoc_home.exists()


def test_rm_removes_named_video_and_refuses_unknown_names(
    plain_mp4: Path, vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["prepare", str(plain_mp4)]) == 0
    work = only_video(vidoc_home)
    assert main(["rm", "没有这个", work.name]) == 1
    assert work.exists(), "有一个名字不对就一个都不删"
    assert work.name in capsys.readouterr().err
    assert main(["rm", work.name]) == 0
    assert not work.exists()
    assert main(["rm", "../.."]) == 1


def test_clean_needs_yes(
    plain_mp4: Path, vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["prepare", str(plain_mp4)]) == 0
    work = only_video(vidoc_home)
    capsys.readouterr()
    assert main(["clean"]) == 1
    assert work.exists()
    assert work.name in capsys.readouterr().out
    assert main(["clean", "--yes"]) == 0
    assert list((vidoc_home / "videos").iterdir()) == []


def test_bad_input_leaves_no_video_dir(
    tmp_path: Path, vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    bad = tmp_path / "x.mp4"
    bad.write_text("不是视频")
    assert main(["prepare", str(bad)]) == 2
    assert "不是 MP4" in capsys.readouterr().err
    assert list((vidoc_home / "videos").iterdir()) == []
    assert main(["prepare", str(tmp_path / "没有这个文件.mp4")]) == 2
    assert "找不到" in capsys.readouterr().err


def _fake_installer(home: Path) -> Path:
    """假的 install.sh：只把收到的参数记下来，验证 self 命令把活交给了它。"""
    home.mkdir(parents=True, exist_ok=True)
    script = home / "install.sh"
    script.write_text(f'#!/bin/sh\necho "$@" > "{home}/called"\n', encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    return home / "called"


def test_self_update_and_uninstall_go_through_the_installed_script(
    vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    called = _fake_installer(vidoc_home)
    assert main(["self", "update"]) == 0
    assert called.read_text().strip() == "update"
    assert main(["self", "uninstall"]) == 1, "卸载会删掉全部产物，不加 --yes 只说明会删什么"
    assert str(vidoc_home) in capsys.readouterr().out
    assert main(["self", "uninstall", "--yes"]) == 0
    assert called.read_text().strip() == "uninstall"


def test_self_commands_explain_how_to_install_when_not_installed(
    vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["self", "update"]) == 1
    assert "install.sh" in capsys.readouterr().err
