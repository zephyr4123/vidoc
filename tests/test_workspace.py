"""产物放在哪：全局唯一的 ~/.vidoc/，一个视频一个目录。"""

from pathlib import Path

import pytest

from vidoc import workspace

FP = "3f2a9c1e" + "0" * 56


def test_home_is_dot_vidoc_in_user_home_unless_moved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("VIDOC_HOME", raising=False)
    assert workspace.home() == Path.home() / ".vidoc"
    monkeypatch.setenv("VIDOC_HOME", str(tmp_path / "elsewhere"))
    assert workspace.home() == tmp_path / "elsewhere"


def test_dir_name_keeps_readable_words_and_short_fingerprint() -> None:
    assert (
        workspace.dir_name("Snug × ToDesk 适配上线（无配乐）", FP)
        == "Snug-ToDesk-适配上线-无配乐-3f2a9c1e"
    )
    assert workspace.dir_name("???", FP) == "video-3f2a9c1e"
    assert len(workspace.dir_name("长" * 200, FP)) <= 49


def test_same_content_reuses_its_dir_even_under_another_name(tmp_path: Path) -> None:
    videos = tmp_path / "videos"
    old = videos / "a-3f2a9c1e"
    old.mkdir(parents=True)
    assert workspace.video_dir(videos, "b", FP) == old
    other = "87654321" + "0" * 56
    assert workspace.video_dir(videos, "b", other) == videos / "b-87654321"
