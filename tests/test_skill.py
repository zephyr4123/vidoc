"""skill/SKILL.md 是 agent 的读法：写的命令、写法、路径规则必须和代码一致。"""

import re
from pathlib import Path

import pytest

from vidoc.cli import main
from vidoc.watch.detail.core import CROP_EXAMPLE, MAX_CELLS, WAYS
from vidoc.watch.grid.contract import extra_file
from vidoc.watch.index.contract import speech_file

GUIDE = (Path(__file__).parents[1] / "skill" / "SKILL.md").read_text(encoding="utf-8")


def test_guide_opens_with_the_skill_header_every_client_reads() -> None:
    head = re.match(r"---\nname: vidoc\ndescription: (.+)\n---\n", GUIDE)
    assert head is not None
    assert len(head.group(1)) <= 1024  # 客户端对描述长度的上限


def test_every_command_the_guide_names_exists() -> None:
    named = set(re.findall(r"`vidoc ([a-z]+)", GUIDE))
    assert {"prepare", "frame", "list", "rm", "clean"} <= named
    for command in named:
        with pytest.raises(SystemExit) as e:
            main([command, "--help"])
        assert e.value.code == 0, f"vidoc {command} 不是现有的命令"


def test_guide_teaches_the_forms_and_paths_the_code_uses() -> None:
    for example, _, _ in WAYS:
        assert f"`{example}`" in GUIDE
    assert f"{MAX_CELLS} 帧" in GUIDE
    assert f"`--crop {CROP_EXAMPLE}`" in GUIDE
    assert "`--sheet`" in GUIDE
    assert f"`{extra_file(5)}`" in GUIDE and f"`{extra_file(74)}`" in GUIDE


def test_guide_carries_what_used_to_be_repeated_in_every_map() -> None:
    assert "可能停在转场或数字滚动的中途" in GUIDE
    assert "+N" in GUIDE


def test_guide_leaves_token_costs_out() -> None:
    """干活的 AI 不需要知道 token：各家模型算法不同，写进去它只会乱猜。"""
    assert "token" not in GUIDE.lower()


def test_guide_teaches_where_speech_lives_and_its_exit_code() -> None:
    assert f"`{speech_file(0)}`" in GUIDE
    assert "退出码 4" in GUIDE
    assert "尚未转写" not in GUIDE
