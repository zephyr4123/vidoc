"""开发用命令 vidoc dev：门禁检查与发版，都在 vidoc 源码目录里跑。

真的 uv、gh 会跑全部测试、联网建 Release，这里换成假的：只记下收到的参数；
git 是真的，远端是本机的一个裸仓库，提交、tag、推送都真实发生。
"""

import os
import shutil
import subprocess
from datetime import date
from pathlib import Path

import pytest

from vidoc.cli import main

CHANGELOG = """# 更新日志

## 未发布

- 新增某项能力

## 1.0.0 · 2026-12-18

首个正式版本。
"""


def _git(repo: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True)
    return done.stdout.strip()


@pytest.fixture
def fakes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """假的 uv 和 gh 放在 PATH 最前面，各自把参数（gh 还有标准输入）追加进日志。"""
    bin_dir = tmp_path / "fake-bin"
    bin_dir.mkdir()
    log = tmp_path / "calls.log"
    (bin_dir / "uv").write_text(
        '#!/bin/sh\necho "uv $*" >> "$FAKE_LOG"\n'
        'if [ -n "${VIDOC_TEST_WHISPER_MODEL:-}" ]; then\n'
        '  echo "model=$VIDOC_TEST_WHISPER_MODEL" >> "$FAKE_LOG"\nfi\n'
        'case "$*" in *"$FAKE_UV_FAIL"*) [ -n "$FAKE_UV_FAIL" ] && exit 1;; esac\nexit 0\n'
    )
    (bin_dir / "gh").write_text('#!/bin/sh\necho "gh $*" >> "$FAKE_LOG"\ncat >> "$FAKE_LOG"\n')
    for f in bin_dir.iterdir():
        f.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_LOG", str(log))
    monkeypatch.setenv("FAKE_UV_FAIL", "")
    monkeypatch.delenv("VIDOC_TEST_WHISPER_MODEL", raising=False)
    # 不读开发者自己的 git 设置（如提交签名），身份用测试的
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "gitconfig"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for who in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{who}_NAME", "测试")
        monkeypatch.setenv(f"GIT_{who}_EMAIL", "test@example.com")
    return log


@pytest.fixture
def source(tmp_path: Path, fakes: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """一个最小的 vidoc 源码目录：在 main 上，与远端（本机裸仓库）一致，当前版本 1.0.0。"""
    repo = tmp_path / "vidoc"
    (repo / "skill").mkdir(parents=True)
    (repo / "skill" / "SKILL.md").write_text("# vidoc\n")
    (repo / "pyproject.toml").write_text('[project]\nname = "vidoc"\nversion = "1.0.0"\n')
    (repo / "uv.lock").write_text("version = 1\n")
    (repo / "CHANGELOG.md").write_text(CHANGELOG)
    (repo / "README.md").write_text("![最新版本](https://img.shields.io/badge/x-v1.0.0-blue)\n")
    (repo / "README.en.md").write_text(
        "![Release](https://img.shields.io/badge/release-v1.0.0-blue)\n"
    )
    origin = tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    _git(repo.parent, "init", "-q", "-b", "main", str(repo))
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "初始")
    _git(repo, "remote", "add", "origin", str(origin))
    _git(repo, "push", "-q", "-u", "origin", "main")
    monkeypatch.chdir(repo / "skill")  # 在源码目录的子目录里运行也认得
    return repo


def test_check_runs_every_gate_through_uv(source: Path, fakes: Path) -> None:
    assert main(["dev", "check"]) == 0
    calls = fakes.read_text()
    for gate in ("pytest", "ruff check", "ruff format --check", "mypy", "lint-imports"):
        assert f"uv run {gate}" in calls
    assert "model=" not in calls


def test_check_stops_at_the_failing_gate_and_names_it(
    source: Path, fakes: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("FAKE_UV_FAIL", "mypy")
    assert main(["dev", "check"]) == 1
    assert "mypy" in capsys.readouterr().err
    assert "lint-imports" not in fakes.read_text()


@pytest.mark.skipif(shutil.which("say") is None, reason="真模型转写测试要用 macOS 的 say")
def test_check_with_whisper_points_the_real_model_test_at_the_installed_model(
    source: Path, fakes: Path, vidoc_home: Path
) -> None:
    model = vidoc_home / "models" / "ggml-small.bin"
    model.parent.mkdir(parents=True)
    model.write_bytes(b"model")
    assert main(["dev", "check", "--whisper"]) == 0
    assert f"model={model}" in fakes.read_text()


def test_check_with_whisper_but_no_model_says_how_to_get_it(
    source: Path, fakes: Path, vidoc_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["dev", "check", "--whisper"]) == 1
    assert "vidoc speech" in capsys.readouterr().err
    assert not fakes.exists()


def test_release_stamps_the_changelog_bumps_tags_pushes_and_publishes(
    source: Path, fakes: Path
) -> None:
    assert main(["dev", "release", "1.1.0"]) == 0
    assert 'version = "1.1.0"' in (source / "pyproject.toml").read_text()
    assert "-v1.1.0-blue" in (source / "README.md").read_text()
    assert "-v1.1.0-blue" in (source / "README.en.md").read_text()
    changelog = (source / "CHANGELOG.md").read_text()
    assert f"## 1.1.0 · {date.today().isoformat()}\n\n- 新增某项能力" in changelog
    assert "未发布" not in changelog
    assert _git(source, "log", "-1", "--format=%s") == "发版 1.1.0"
    assert _git(source, "status", "--porcelain") == ""
    remote = _git(source, "ls-remote", "origin")
    assert "refs/tags/v1.1.0" in remote
    assert _git(source, "rev-parse", "HEAD") in remote
    calls = fakes.read_text()
    assert "uv lock" in calls and "uv run pytest" in calls
    notes = calls[calls.index("gh release create v1.1.0") :]
    assert "新增某项能力" in notes
    assert "首个正式版本" not in notes


@pytest.mark.parametrize(
    ("version", "why"),
    [("1.1", "X.Y.Z"), ("1.0.0", "比当前 1.0.0 新"), ("0.9.0", "比当前 1.0.0 新")],
)
def test_release_refuses_bad_versions_and_changes_nothing(
    source: Path, fakes: Path, capsys: pytest.CaptureFixture[str], version: str, why: str
) -> None:
    head = _git(source, "rev-parse", "HEAD")
    assert main(["dev", "release", version]) == 1
    assert why in capsys.readouterr().err
    assert _git(source, "rev-parse", "HEAD") == head
    assert _git(source, "status", "--porcelain") == ""
    assert not fakes.exists()


@pytest.mark.parametrize(
    "changelog", ["# 更新日志\n\n## 1.0.0\n\n首个正式版本。\n", "## 未发布\n\n## 1.0.0\n"]
)
def test_release_needs_an_unreleased_section_with_content(
    source: Path, fakes: Path, capsys: pytest.CaptureFixture[str], changelog: str
) -> None:
    (source / "CHANGELOG.md").write_text(changelog)
    _git(source, "commit", "-q", "-am", "改更新日志")
    _git(source, "push", "-q")
    assert main(["dev", "release", "1.1.0"]) == 1
    assert "## 未发布" in capsys.readouterr().err
    assert _git(source, "status", "--porcelain") == ""
    assert not fakes.exists()


def test_release_refuses_a_dirty_tree_or_another_branch(
    source: Path, fakes: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (source / "README.md").write_text("改了没提交\n")
    assert main(["dev", "release", "1.1.0"]) == 1
    assert "未提交" in capsys.readouterr().err
    _git(source, "checkout", "-q", "--", "README.md")
    _git(source, "checkout", "-q", "-b", "feature")
    assert main(["dev", "release", "1.1.0"]) == 1
    assert "main" in capsys.readouterr().err
    assert "refs/tags" not in _git(source, "ls-remote", "origin")


def test_release_stops_before_committing_when_a_gate_fails(
    source: Path, fakes: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("FAKE_UV_FAIL", "pytest")
    head = _git(source, "rev-parse", "HEAD")
    assert main(["dev", "release", "1.1.0"]) == 1
    err = capsys.readouterr().err
    assert "pytest" in err and "git checkout" in err
    assert _git(source, "rev-parse", "HEAD") == head
    assert "gh " not in fakes.read_text()
    assert "refs/tags" not in _git(source, "ls-remote", "origin")


def test_dev_outside_the_source_tree_says_where_to_run(
    tmp_path: Path, fakes: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    assert main(["dev", "check"]) == 1
    assert "源码目录" in capsys.readouterr().err
