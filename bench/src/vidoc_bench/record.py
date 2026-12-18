"""统一格式：四家的会话记录各不相同，适配器都转成这里的样子，跨客户端才能并排看。

原始记录原样留在 raw/，这里只是读出来的结果；读法改了可以对着原始记录重读（vidoc-bench reparse）。
"""

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

STDOUT = "stdout.jsonl"
TIMES = "stdout.times"


@dataclass
class Step:
    t: float | None  # 这一步的输出到达时距开始的秒数
    kind: str  # tool / text / thinking
    tool: str = ""
    input: str = ""  # 参数摘要
    output: str = ""  # 结果摘要
    images: list[str] = field(default_factory=list)  # 这一步交给模型的图
    media: list[str] = field(default_factory=list)  # 整段交给模型的视频、音频（模型原生看、听）
    error: bool = False


@dataclass
class Usage:
    """token 按类型分开记，不折算成钱。各家口径写在 note 里（比如推理 token 含不含在输出里）。"""

    input: int = 0  # 不含缓存读的输入
    cache_read: int = 0
    cache_write: int = 0
    output: int = 0
    reasoning: int | None = None  # None：这家的记录里没有单列
    note: str = ""


@dataclass
class Trajectory:
    model: str = ""
    steps: list[Step] = field(default_factory=list)
    usage: Usage = field(default_factory=Usage)
    answer: str = ""
    loaded: dict[str, list[str]] = field(default_factory=dict)  # 这次加载了哪些 skill、MCP、插件
    problems: list[str] = field(default_factory=list)  # 核对出的问题：多加载了东西、派了子 agent

    def to_json(self) -> dict[str, object]:
        return asdict(self)


def as_dict(value: object) -> dict[str, object]:
    """事件里取一层对象；各家事件的字段时有时无，不是对象就当空的。"""
    return value if isinstance(value, dict) else {}


def as_dicts(value: object) -> list[dict[str, object]]:
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def count(value: object) -> int:
    """事件里的 token 数；没报、报 null 记 0。"""
    return int(value) if isinstance(value, int | float) else 0


def clip(text: str, limit: int = 400) -> str:
    text = text.strip()
    return text if len(text) <= limit else text[:limit] + f"…（共 {len(text)} 字）"


def stdout_events(raw: Path) -> list[tuple[float | None, dict[str, object]]]:
    """客户端的实时输出，每行一个 JSON，配上到达时间。

    不是 JSON 的行跳过（有的客户端会夹提示文字）。
    """
    lines = (raw / STDOUT).read_text(encoding="utf-8", errors="replace").splitlines()
    times_file = raw / TIMES
    times = times_file.read_text().split() if times_file.exists() else []
    out: list[tuple[float | None, dict[str, object]]] = []
    for i, line in enumerate(lines):
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict):
            out.append((float(times[i]) if i < len(times) else None, event))
    return out
