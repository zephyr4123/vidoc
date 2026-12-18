"""d 组：pi agent（开源，工具只有 read、bash、edit、write）+ 豆包。

型号和档位待定，冒烟先用 Seed 2.2 Turbo。

--agent-dir 指到这次的 HOME 里；pi 装在评测目录的 node_modules（不装进全局）。
模型经火山方舟的 OpenAI 兼容接口接入，models.json 里只写 $ARK_API_KEY 的引用，
key 启动时从 ~/.config/ark.env 读进环境变量，不进命令行参数、不落盘。
"""

import json
import re
from pathlib import Path

from vidoc_bench.clients.base import Launch
from vidoc_bench.env.arm import Arm
from vidoc_bench.env.layout import RunDir
from vidoc_bench.record import (
    Step,
    Trajectory,
    Usage,
    as_dict,
    as_dicts,
    clip,
    count,
    stdout_events,
)

MODEL = "doubao-seed-2-2-turbo-261215"
PROVIDER = "ark"
BASE_URL = "https://ark.cn-beijing.volces.com/api/v3"
KEY_FILE = Path.home() / ".config" / "ark.env"
KEY_NAME = "ARK_API_KEY"
PI = Path(__file__).resolve().parents[3] / "node_modules" / ".bin" / "pi"


class Pi:
    name = "pi"
    # Node 的编译缓存建在 TMPDIR 下
    state: tuple[str, ...] = ("home/.pi", "tmp/node-compile-cache")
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
        return Launch(argv=argv, env={KEY_NAME: _key()})

    def cleanup(self, run: RunDir) -> None:
        pass  # key 只在环境变量里，磁盘上没有要拆的

    def parse(self, run: RunDir, arm: Arm) -> Trajectory:
        traj = Trajectory(model=MODEL)
        args: dict[str, str] = {}
        u = Usage(note="reasoning 是 pi 报的 reasoning，含在 output 里")
        u.reasoning = 0
        for t, ev in stdout_events(run.raw):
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
                args[str(ev.get("toolCallId"))] = json.dumps(ev.get("args"), ensure_ascii=False)
            elif kind == "tool_execution_end":
                content = as_dicts(as_dict(ev.get("result")).get("content"))
                texts = " ".join(str(c.get("text", "")) for c in content if c.get("type") == "text")
                images = sum(1 for c in content if c.get("type") == "image")
                given = args.get(str(ev.get("toolCallId")), "")
                path = str(as_dict(json.loads(given) if given else {}).get("path", "内联图片"))
                traj.steps.append(
                    Step(
                        t,
                        "tool",
                        str(ev.get("toolName")),
                        clip(given),
                        clip(texts),
                        [path] * images,
                        error=bool(ev.get("isError")),
                    )
                )
            elif kind == "agent_end" and ev.get("willRetry"):
                traj.problems.append("pi 结束时说还要重试")
        traj.usage = u
        with_vidoc = arm.skill(run) is not None
        if with_vidoc and "vidoc" not in traj.loaded.get("skills", []):
            traj.problems.append("装 vidoc 的组里没有 vidoc skill")
        if not with_vidoc and "vidoc" in traj.loaded.get("skills", []):
            traj.problems.append("不装 vidoc 的组里出现了 vidoc skill")
        return traj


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
