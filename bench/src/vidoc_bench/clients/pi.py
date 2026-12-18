"""d 组：pi agent（开源，工具只有 read、bash、edit、write）+ 豆包。

型号 Seed 2.1 Pro（固定版本）。档位用方舟的默认：models.json 不标 reasoning，pi 就不发任何推理参数。

--agent-dir 指到这次的 HOME 里；pi 装在评测目录的 node_modules（不装进全局）。
pi 把自己包目录里的文档路径写进系统提示，评测目录的路径带 vidoc、通向别的运行的结果：
包目录克隆一份到中性路径（TOOLS_ROOT），用 PI_PACKAGE_DIR 指过去。
模型经火山方舟的 OpenAI 兼容接口接入，models.json 里只写 $ARK_API_KEY 的引用，
key 启动时从 ~/.config/ark.env 读进环境变量，不进命令行参数、不落盘。
"""

import json
import re
from pathlib import Path

from vidoc_bench.clients.base import Launch
from vidoc_bench.env import files
from vidoc_bench.env.arm import Arm
from vidoc_bench.env.layout import BENCH, TOOLS_ROOT, RunDir
from vidoc_bench.record import (
    Step,
    Trajectory,
    Usage,
    as_dict,
    as_dicts,
    clip,
    content_parts,
    count,
    stdout_events,
)

MODEL = "doubao-seed-2-1-pro-260915"
PROVIDER = "ark"
BASE_URL = "https://ark.cn-beijing.volces.com/api/v3"
KEY_FILE = Path.home() / ".config" / "ark.env"
KEY_NAME = "ARK_API_KEY"
PI = BENCH / "node_modules" / ".bin" / "pi"
PACKAGE = BENCH / "node_modules" / "@earendil-works" / "pi-coding-agent"


class Pi:
    name = "pi"
    # Node 的编译缓存建在 TMPDIR 下
    state: tuple[str, ...] = ("home/.pi", "tmp/node-compile-cache")
    scratch: tuple[str, ...] = ()
    warm: tuple[str, ...] = ("tmp/node-compile-cache",)

    def preflight(self) -> None:
        if not PI.exists():
            raise RuntimeError(f"没装 pi（{PI}），在 bench/ 下 npm ci")
        _key()

    def prepare(self, run: RunDir, arm: Arm) -> None:
        agent = run.home / ".pi" / "agent"
        agent.mkdir(mode=0o700, parents=True)
        models = {
            "providers": {
                PROVIDER: {
                    "baseUrl": BASE_URL,
                    "api": "openai-completions",
                    "apiKey": f"${KEY_NAME}",
                    "models": [{"id": MODEL, "input": ["text", "image"]}],
                }
            }
        }
        (agent / "models.json").write_text(json.dumps(models, indent=1))
        skill = arm.skill(run)
        if skill is not None:
            skills = run.home / ".agents" / "skills"
            skills.mkdir(parents=True)
            (skills / "vidoc").symlink_to(skill)

    def launch(self, run: RunDir, arm: Arm, prompt: str) -> Launch:
        argv = [
            str(PI),
            "--agent-dir",
            str(run.home / ".pi" / "agent"),
            "--mode",
            "json",
            "--model",
            f"{PROVIDER}/{MODEL}",
            prompt,
        ]
        return Launch(argv=argv, env={KEY_NAME: _key(), "PI_PACKAGE_DIR": str(_neutral_package())})

    def cleanup(self, run: RunDir) -> None:
        pass  # key 只在环境变量里，磁盘上没有要拆的

    def parse(self, run: RunDir, arm: Arm) -> Trajectory:
        traj = Trajectory(model=MODEL)
        args: dict[str, dict[str, object]] = {}
        u = Usage(note="reasoning 是 pi 报的 reasoning，含在 output 里")
        u.reasoning = 0
        for t, ev in stdout_events(run.stdout, run.times):
            kind = ev.get("type")
            if kind == "message_end":
                msg = as_dict(ev.get("message"))
                if msg.get("role") == "system":
                    traj.loaded = {"skills": _skills(msg)}
                if msg.get("role") != "assistant":
                    continue
                traj.model = str(msg.get("model", traj.model))
                mu = as_dict(msg.get("usage"))
                u.input += count(mu.get("input"))
                u.output += count(mu.get("output"))
                u.cache_read += count(mu.get("cacheRead"))
                u.cache_write += count(mu.get("cacheWrite"))
                u.reasoning += count(mu.get("reasoning"))
                for block in as_dicts(msg.get("content")):
                    if block.get("type") == "text" and str(block.get("text", "")).strip():
                        traj.answer = str(block.get("text"))
                        traj.steps.append(Step(t, "text", output=clip(traj.answer)))
                    elif block.get("type") == "thinking":
                        traj.steps.append(
                            Step(t, "thinking", output=clip(str(block.get("thinking"))))
                        )
            elif kind == "tool_execution_start":
                args[str(ev.get("toolCallId"))] = as_dict(ev.get("args"))
            elif kind == "tool_execution_end":
                text, images = content_parts(as_dict(ev.get("result")).get("content"))
                given = args.get(str(ev.get("toolCallId")), {})
                path = given.get("path")
                # 模型给的路径相对工作目录
                seen = str(run.work / path) if isinstance(path, str) and path else ""
                traj.steps.append(
                    Step(
                        t,
                        "tool",
                        str(ev.get("toolName")),
                        clip(json.dumps(given, ensure_ascii=False)),
                        clip(text),
                        [seen] * images,
                        error=bool(ev.get("isError")),
                    )
                )
            elif kind == "agent_end" and ev.get("willRetry"):
                traj.problems.append("pi 结束时说还要重试")
        traj.usage = u
        return traj


def _neutral_package() -> Path:
    """pi 的包目录在中性路径下的克隆（APFS 克隆不占空间）；按版本分目录，升级 pi 后自动换新。"""
    version = json.loads((PACKAGE / "package.json").read_text(encoding="utf-8"))["version"]
    dest = TOOLS_ROOT / f"pi-coding-agent-{version}"
    if not dest.exists():
        TOOLS_ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
        files.clone(PACKAGE, dest)
    return dest


def _skills(system: dict[str, object]) -> list[str]:
    """系统提示里列出的 skill 名字。"""
    text = json.dumps(as_dict(system.get("sections")), ensure_ascii=False)
    return sorted(set(re.findall(r"<name>([\w:.-]+)</name>", text)))


def _key() -> str:
    """从 ~/.config/ark.env 读 ARK_API_KEY（允许 export 前缀和引号）。不打印值。"""
    if not KEY_FILE.exists():
        raise RuntimeError(f"没有 {KEY_FILE}，d 组需要火山方舟的 key")
    for line in KEY_FILE.read_text().splitlines():
        line = line.strip().removeprefix("export ").strip()
        if line.startswith(f"{KEY_NAME}="):
            value = line.split("=", 1)[1].strip().strip("'\"")
            if value:
                return value
    raise RuntimeError(f"{KEY_FILE} 里没有 {KEY_NAME}")
