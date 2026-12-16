import os
from pathlib import Path

import pytest

from vidoc import contract_io


def test_two_processes_writing_the_same_file_do_not_trip_each_other(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """prepare 和 audio 同时跑，两个进程都会写取材结果。一个写好临时文件、还没改名时，另一个
    完整写了一遍：两边都不能出错，也不能让读的人读到写了一半的文件，临时文件不留下。"""
    path = tmp_path / "source.json"
    real_replace = os.replace
    interleaved = False

    def replace(src: str | os.PathLike[str], dst: str | os.PathLike[str]) -> None:
        nonlocal interleaved
        if not interleaved:
            interleaved = True
            monkeypatch.setattr(os, "getpid", lambda: 222)
            contract_io.write_text(path, "B")
        real_replace(src, dst)

    monkeypatch.setattr(os, "getpid", lambda: 111)
    monkeypatch.setattr(os, "replace", replace)
    contract_io.write_text(path, "A")
    assert path.read_text() == "A"
    assert list(tmp_path.iterdir()) == [path]
