"""统一格式：四家的会话记录各不相同，适配器都转成这里的样子，跨客户端才能并排看。

原始记录原样留在 raw/，这里只是读出来的结果；读法改了可以对着原始记录重读（vidoc-bench reparse）。
"""

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path


@dataclass
class Step:
    t: float | None  # 这一步做完（结果到达）时距开跑的秒数；四家同一口径
    kind: str  # tool / text / thinking
    tool: str = ""
    input: str = ""  # 参数摘要
    output: str = ""  # 结果摘要
    # 这一步交给模型的图、整段交给模型的视频和音频（模型原生看、听）。一项一个，写路径：
    # 运行目录里的写成"区域/相对路径"（如 vidoc-home/videos/…/m0000-p1.jpg），拿不到路径的写空串
    images: list[str] = field(default_factory=list)
    media: list[str] = field(default_factory=list)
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
    problems: list[str] = field(
        default_factory=list
    )  # 这一格可能不能用的原因：多加载了东西、派了子 agent
    # 订阅额度用了百分之几：窗口（five_hour、seven_day）→ [这次第一次报的, 最后一次报的]。
    # 共用账号里别人同时在用的也算在里面；客户端报了才有（Claude、Codex）
    quota: dict[str, list[float]] = field(default_factory=dict)

    def to_json(self) -> dict[str, object]:
        return asdict(self)

    def quota_seen(self, window: str, percent: float) -> None:
        first = self.quota.get(window, [percent])[0]
        self.quota[window] = [first, percent]


def as_dict(value: object) -> dict[str, object]:
    """事件里取一层对象；各家事件的字段时有时无，不是对象就当空的。"""
    return value if isinstance(value, dict) else {}


def as_dicts(value: object) -> list[dict[str, object]]:
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def count(value: object) -> int:
    """事件里的整数（token 数、序号）；没报、报 null 记 0。"""
    return int(value) if isinstance(value, int | float) else 0


def clip(text: str, limit: int = 400) -> str:
    text = text.strip()
    return text if len(text) <= limit else text[:limit] + f"…（共 {len(text)} 字）"


def content_parts(content: object) -> tuple[str, int]:
    """工具结果的内容块（{type: text|image}，或者直接是字符串）：拼起来的文字、图的张数。"""
    if isinstance(content, str):
        return content, 0
    blocks = as_dicts(content)
    text = " ".join(str(b.get("text", "")) for b in blocks if b.get("type") == "text")
    return text, sum(1 for b in blocks if b.get("type") == "image")


def _lines(path: Path) -> list[str]:
    # 只按 \n 切：写的时候就是逐行写的；JSON 字符串里可能有 U+2028 这类 splitlines 也会切的字符
    text = path.read_text(encoding="utf-8", errors="replace")
    return text.removesuffix("\n").split("\n") if text else []


def read_jsonl(path: Path) -> tuple[list[dict[str, object]], int]:
    """每行一个 JSON 对象的文件：读得出的行，和读不出的行数（调用方要报出来，不能当没有）。"""
    rows, bad = [], 0
    for line in _lines(path):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            bad += 1
            continue
        if isinstance(row, dict):
            rows.append(row)
        else:
            bad += 1
    return rows, bad


def stdout_events(stdout: Path, times: Path) -> list[tuple[float | None, dict[str, object]]]:
    """客户端的实时输出，每行一个 JSON，配上到达时间（stdout.times 一行对一行）。

    读不出的行跳过；有几行读不出由 runner 统一记进问题清单（四家现在都只输出 JSON）。
    """
    stamps = times.read_text().split() if times.exists() else []
    out: list[tuple[float | None, dict[str, object]]] = []
    for i, line in enumerate(_lines(stdout)):
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict):
            out.append((float(stamps[i]) if i < len(stamps) else None, event))
    return out
