"""vidoc 自己装自己：install、update、uninstall。

真正的 uv 要联网下载，这里换成一个假的 uv，只核对 vidoc 交给它的参数和目录；
真机安装的端到端验证在临时家目录里另外跑。
"""

import re
import stat
from pathlib import Path

import pytest

from vidoc import installer
from vidoc.cli import main

ORIGINAL = "# 用户原有配置\nalias ll='ls -l'\n"


@pytest.fixture
def user_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """假的用户家目录和 zsh：PATH 只会加进这里的 .zshrc。"""
    home = tmp_path / "user"
    home.mkdir()
    (home / ".zshrc").write_text(ORIGINAL, encoding="utf-8")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("SHELL", "/bin/zsh")
    monkeypatch.delenv("ZDOTDIR", raising=False)
    return home


@pytest.fixture
def fake_uv(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """假的 uv：记下每次调用的参数和目录变量；export 写出约束文件，tool install 放出 vidoc 命令。"""
    log = tmp_path / "uv.log"
    script = tmp_path / "fake-uv"
    script.write_text(
        f"""#!/bin/sh
dirs="tool=$UV_TOOL_DIR bin=$UV_TOOL_BIN_DIR python=$UV_PYTHON_INSTALL_DIR"
echo "$* | $dirs cache=$UV_CACHE_DIR" >> "{log}"
case "$1" in
  --version) echo "uv 0.0.0-fake" ;;
  export) while [ $# -gt 0 ]; do [ "$1" = -o ] && echo "numpy==2.5.5" > "$2"; shift; done ;;
  tool) mkdir -p "$UV_TOOL_BIN_DIR" && touch "$UV_TOOL_BIN_DIR/vidoc" ;;
esac
""",
        encoding="utf-8",
    )
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("VIDOC_UV", str(script))
    return log


@pytest.fixture
def source(tmp_path: Path) -> Path:
    src = tmp_path / "vidoc-src"
    src.mkdir()
    (src / "pyproject.toml").write_text("[project]\nname = 'vidoc'\n", encoding="utf-8")
    (src / "uv.lock").write_text("", encoding="utf-8")
    return src


def test_install_puts_everything_under_vidoc_home_and_pins_deps(
    vidoc_home: Path, user_home: Path, fake_uv: Path, source: Path
) -> None:
    assert main(["install", "--from", str(source)]) == 0
    assert (vidoc_home / "bin" / "vidoc").exists()
    assert (vidoc_home / "env" / "uv").exists(), "uv 拷了一份私有的"
    assert (vidoc_home / "source").read_text(encoding="utf-8").strip() == str(source)
    calls = fake_uv.read_text(encoding="utf-8").splitlines()
    export = next(c for c in calls if c.startswith("export"))
    tool = next(c for c in calls if c.startswith("tool install"))
    assert "--frozen" in export and "--no-dev" in export
    assert "--managed-python" in tool and "--constraints" in tool and f"--from {source}" in tool
    for d in ("tool=", "bin=", "python=", "cache="):
        assert f"{d}{vidoc_home}" in tool, f"{d} 没有指到 vidoc 的家目录"
    rc = (user_home / ".zshrc").read_text(encoding="utf-8")
    assert rc.startswith(ORIGINAL)
    assert f'export PATH="{vidoc_home / "bin"}:$PATH"' in rc


def test_update_reinstalls_from_recorded_source_without_duplicating_path(
    vidoc_home: Path, user_home: Path, fake_uv: Path, source: Path
) -> None:
    assert main(["install", "--from", str(source)]) == 0
    assert main(["update"]) == 0
    tools = [c for c in fake_uv.read_text(encoding="utf-8").splitlines() if c.startswith("tool")]
    assert len(tools) == 2 and f"--from {source}" in tools[1]
    assert (user_home / ".zshrc").read_text(encoding="utf-8").count(installer.MARK_BEGIN) == 1


def test_update_before_install_says_how_to_install(
    vidoc_home: Path, user_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["update"]) == 1
    assert "install.sh" in capsys.readouterr().err


def test_install_rejects_a_dir_that_is_not_vidoc_source(
    vidoc_home: Path, user_home: Path, fake_uv: Path, tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    assert main(["install", "--from", str(tmp_path)]) == 1
    assert "不是 vidoc 源码目录" in capsys.readouterr().err


def test_uninstall_needs_yes_then_removes_home_and_path(
    vidoc_home: Path, user_home: Path, fake_uv: Path, source: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    assert main(["install", "--from", str(source)]) == 0
    capsys.readouterr()
    assert main(["uninstall"]) == 1
    assert str(vidoc_home) in capsys.readouterr().out
    assert vidoc_home.exists()
    assert main(["uninstall", "--yes"]) == 0
    assert not vidoc_home.exists()
    assert (user_home / ".zshrc").read_text(encoding="utf-8") == ORIGINAL


def test_uninstall_refuses_a_home_holding_things_vidoc_did_not_make(
    vidoc_home: Path, user_home: Path
) -> None:
    """VIDOC_HOME 指错了地方也不能把别的东西删掉。"""
    (vidoc_home / "videos").mkdir(parents=True)
    (vidoc_home / "我的论文.docx").write_text("别删", encoding="utf-8")
    with pytest.raises(installer.InstallError, match=re.escape("我的论文.docx")):
        installer.uninstall(vidoc_home)
    assert (vidoc_home / "我的论文.docx").exists()


def test_path_block_keeps_symlinked_rc_a_symlink(user_home: Path, tmp_path: Path) -> None:
    """dotfiles 常把 .zshrc 链到仓库里：写回时要写进原文件，不能把链接换成普通文件。"""
    real = tmp_path / "dotfiles" / "zshrc"
    real.parent.mkdir()
    real.write_text(ORIGINAL, encoding="utf-8")
    rc = user_home / ".zshrc"
    rc.unlink()
    rc.symlink_to(real)
    assert installer.add_path(rc, tmp_path / "bin")
    assert not installer.add_path(rc, tmp_path / "bin"), "已经加过，第二次不该再改文件"
    assert rc.is_symlink()
    assert real.read_text(encoding="utf-8").count(installer.MARK_BEGIN) == 1
    installer.remove_path(rc)
    assert real.read_text(encoding="utf-8") == ORIGINAL
