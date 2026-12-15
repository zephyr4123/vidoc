"""取材这一步的外壳：校验输入并写 source.json。"""

from pathlib import Path

from vidoc import contract_io
from vidoc.split.probe import contract as out
from vidoc.split.probe.impl import local_file


def run(video: Path, fingerprint: str, workdir: Path) -> out.Source:
    source = local_file.probe(video, fingerprint)
    contract_io.write(workdir / out.FILE, source)
    return source
