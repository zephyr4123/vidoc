"""按契约读写步骤的输出文件：写入前校验、原子落盘；读出时先查格式版本再校验。"""

import hashlib
import json
import os
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError


class ContractError(Exception):
    """作业目录里的文件不符合当前契约：版本过旧或内容损坏。"""


class OldVersion(ContractError):
    """格式版本对不上：旧版 vidoc 留下的。那一步的戳里有代码指纹，再跑就按新版重写。"""


def write[M: BaseModel](path: Path, model: M) -> None:
    write_text(path, model.model_dump_json(indent=2))


def write_text(path: Path, text: str) -> None:
    # 先写临时文件再改名，中断时不会留下半截文件被下游误读；临时文件名带进程号：browse 和
    # audio 同时跑时都会写取材结果，共用一个临时文件会互相截断、改名时找不到文件
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def digest(path: Path) -> str:
    """文件内容的指纹：增量戳、按需取的图的版本，和"图表上叠的是哪一份"都按它比。"""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read[M: BaseModel](path: Path, model: type[M]) -> M:
    try:
        raw: Any = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise ContractError(f"{path} 不是合法的 JSON，文件已损坏：{e}") from e
    expected = model.model_fields["version"].default
    found = raw.get("version") if isinstance(raw, dict) else None
    if found != expected:
        raise OldVersion(f"{path} 的格式版本是 {found}，当前要求 {expected}")
    try:
        return model.model_validate(raw)
    except ValidationError as e:
        raise ContractError(f"{path} 内容不符合契约：{e}") from e
