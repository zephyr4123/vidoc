"""vidoc 自己装自己：install、update、uninstall，以及把 skill 链进 agent 客户端。

真正的 uv 要联网下载，这里换成一个假的 uv，只核对 vidoc 交给它的参数和目录；
真机安装的端到端验证在临时家目录里另外跑。
"""

import os
import re
import stat
import tomllib
from pathlib import Path

import pytest

from tests.conftest import put_key
from vidoc import installer, workspace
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
    (src / "skill").mkdir()
    (src / "skill" / "SKILL.md").write_text(GUIDE_V1, encoding="utf-8")
    return src


GUIDE_V1 = "---\nname: vidoc\ndescription: 第一版\n---\n"
GUIDE_V2 = "---\nname: vidoc\ndescription: 第二版\n---\n"


@pytest.fixture
def installed(vidoc_home: Path, user_home: Path, fake_uv: Path, source: Path) -> Path:
    assert main(["install", "--from", str(source)]) == 0
    return vidoc_home


def test_version_reports_the_version_in_pyproject(capsys: pytest.CaptureFixture[str]) -> None:
    """发版只改 pyproject.toml 一处，装好的命令报的就是它。"""
    pyproject = tomllib.loads((Path(__file__).parents[1] / "pyproject.toml").read_text())
    with pytest.raises(SystemExit) as done:
        main(["--version"])
    assert done.value.code == 0
    assert capsys.readouterr().out.strip() == f"vidoc {pyproject['project']['version']}"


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
    assert (vidoc_home / "skill" / "SKILL.md").read_text(encoding="utf-8") == GUIDE_V1


def test_update_reinstalls_from_recorded_source_without_duplicating_path(
    vidoc_home: Path, user_home: Path, fake_uv: Path, source: Path
) -> None:
    assert main(["install", "--from", str(source)]) == 0
    assert main(["update"]) == 0
    tools = [c for c in fake_uv.read_text(encoding="utf-8").splitlines() if c.startswith("tool")]
    assert len(tools) == 2 and f"--from {source}" in tools[1]
    assert (user_home / ".zshrc").read_text(encoding="utf-8").count(installer.MARK_BEGIN) == 1


def test_update_takes_the_guide_from_the_source_being_installed(
    installed: Path, source: Path, user_home: Path
) -> None:
    """升级时运行的是旧版代码：skill 要从这次装的源码拷，不能拷旧版自己带的。"""
    client = user_home / ".claude" / "skills"
    client.parent.mkdir()
    assert main(["skill", str(client)]) == 0
    (source / "skill" / "SKILL.md").write_text(GUIDE_V2, encoding="utf-8")
    assert main(["update"]) == 0
    assert (client / "vidoc" / "SKILL.md").read_text(encoding="utf-8") == GUIDE_V2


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


def test_install_tells_how_to_hand_the_skill_to_an_agent(
    vidoc_home: Path, user_home: Path, fake_uv: Path, source: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    assert main(["install", "--from", str(source)]) == 0
    # 写成命令：只说"运行 vidoc skill"，实测 agent 当成去找一份叫 vidoc 的 skill
    assert "运行命令 `vidoc skill`，按它的提示" in capsys.readouterr().out


def test_skill_without_a_dir_shows_the_guide_and_how_to_link_it(
    installed: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    capsys.readouterr()
    assert main(["skill"]) == 0
    out = capsys.readouterr().out
    assert str(installed / "skill" / "SKILL.md") in out
    assert "vidoc skill <" in out
    assert "还没有装进任何客户端" in out


def test_skill_links_into_a_client_dir_and_records_it(
    installed: Path, user_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    client = user_home / ".claude" / "skills"
    client.parent.mkdir()  # 客户端在，它的 skill 目录还没建：vidoc 建
    assert main(["skill", str(client)]) == 0
    link = client / "vidoc"
    assert link.is_symlink() and link.resolve() == (installed / "skill").resolve()
    assert (link / "SKILL.md").read_text(encoding="utf-8") == GUIDE_V1
    assert main(["skill", str(client)]) == 0, "再装一次是幂等的"
    capsys.readouterr()
    assert main(["skill"]) == 0
    assert str(link) in capsys.readouterr().out


def test_skill_does_not_touch_a_vidoc_entry_it_did_not_make(
    installed: Path, user_home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    mine = user_home / ".agents" / "skills" / "vidoc"
    mine.mkdir(parents=True)
    (mine / "SKILL.md").write_text("用户自己的", encoding="utf-8")
    assert main(["skill", str(mine.parent)]) == 1
    assert "没有动" in capsys.readouterr().err
    assert (mine / "SKILL.md").read_text(encoding="utf-8") == "用户自己的"
    other = user_home / ".gemini" / "skills" / "vidoc"
    other.parent.mkdir(parents=True)
    other.symlink_to(tmp_path)
    assert main(["skill", str(other.parent)]) == 1
    assert os.readlink(other) == str(tmp_path)


def test_skill_rejects_a_dir_whose_client_is_not_there(
    installed: Path, user_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """猜错了目录不留垃圾：客户端的目录本身不在，就不建。"""
    assert main(["skill", str(user_home / ".nosuch" / "skills")]) == 1
    assert ".nosuch" in capsys.readouterr().err
    assert not (user_home / ".nosuch").exists()


def test_uninstall_removes_the_links_it_made_and_only_those(
    installed: Path, user_home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    a = user_home / ".claude" / "skills"
    b = user_home / ".agents" / "skills"
    a.parent.mkdir()
    b.parent.mkdir()
    assert main(["skill", str(a)]) == 0
    assert main(["skill", str(b)]) == 0
    (b / "vidoc").unlink()
    (b / "vidoc").symlink_to(tmp_path)  # 用户后来换成了自己的东西：卸载时不碰
    capsys.readouterr()
    assert main(["uninstall"]) == 1
    assert str(a / "vidoc") in capsys.readouterr().out, "确认前列出会删的链接"
    assert main(["uninstall", "--yes"]) == 0
    assert not (a / "vidoc").is_symlink() and a.is_dir()
    assert os.readlink(b / "vidoc") == str(tmp_path)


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


def test_uninstall_removes_downloaded_models(vidoc_home: Path, user_home: Path) -> None:
    """转写模型是 vidoc 自己下载的（~/.vidoc/models/），卸载时一并删掉，不当成别人的东西。"""
    (vidoc_home / workspace.MODELS).mkdir(parents=True)
    (vidoc_home / workspace.MODELS / "ggml-small.bin").write_bytes(b"model")
    installer.uninstall(vidoc_home)
    assert not vidoc_home.exists()


def test_uninstall_says_it_takes_the_keys_and_settings_too_then_does(
    vidoc_home: Path, user_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """密钥和设置都在 ~/.vidoc/ 里：卸载要删整个家目录，确认前写明连它们一起删。"""
    put_key(vidoc_home / workspace.KEYS)
    (vidoc_home / workspace.CONFIG).write_text('[speech]\nengine = "doubao"\n', encoding="utf-8")
    assert main(["uninstall"]) == 1
    out = capsys.readouterr().out
    assert str(vidoc_home / workspace.KEYS) in out and str(vidoc_home / workspace.CONFIG) in out
    installer.uninstall(vidoc_home)
    assert not vidoc_home.exists()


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
