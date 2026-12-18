"""b 组：Codex + GPT-6.3 Astra，effort ultra。

CODEX_HOME 指到这次的 HOME 里，本机的 AGENTS.md、config.toml、插件、hooks、skill 都读不到；
登录把 auth.json 软链过来。Codex 只在访问令牌到期前 5 分钟内刷新，刷新时写新文件再改名，
旧令牌随即作废（refresh_token_reused）：所以开跑前要求令牌还有足够时间；万一跑的时候刷新了，
收尾时把新的 auth.json 写回本机，本机的登录接着用。
"""

import base64
import json
import logging
import os
import re
import shutil
import time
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

log = logging.getLogger(__name__)

MODEL = "gpt-6.3-astra"
EFFORT = "ultra"
CODEX_HOME = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))
AUTH = "auth.json"
MIN_TOKEN_HOURS = 3


class Codex:
    name = "codex"
    state: tuple[str, ...] = ("home/.codex",)
    warm: tuple[str, ...] = (
        "home/.codex/plugins/cache",
        "home/.codex/cache",
        "home/.codex/models_cache.json",
    )

    def preflight(self) -> None:
        left = (_expires_at(CODEX_HOME / AUTH) - time.time()) / 3600
        if left < MIN_TOKEN_HOURS:
            raise RuntimeError(
                f"Codex 的访问令牌只剩 {left:.1f} 小时，跑的时候会刷新、把本机登录作废；"
                "先在本机跑一条 codex 命令（如 codex exec 'hi'）续上再来"
            )

    def prepare(self, run: RunDir, arm: Arm) -> None:
        home = run.home / ".codex"
        home.mkdir(mode=0o700)
        (home / AUTH).symlink_to(CODEX_HOME / AUTH)
        skill = arm.skill(run)
        if skill is not None:
            skills = run.home / ".agents" / "skills"
            skills.mkdir(parents=True)
            (skills / "vidoc").symlink_to(skill)

    def launch(self, run: RunDir, arm: Arm, prompt: str) -> Launch:
        codex = shutil.which("codex")
        if codex is None:
            raise RuntimeError("本机找不到 codex")
        argv = [
            codex,
            "exec",
            "--json",
            "--skip-git-repo-check",
            "--dangerously-bypass-approvals-and-sandbox",
            "-m",
            MODEL,
            "-c",
            f'model_reasoning_effort="{EFFORT}"',
            "-C",
            str(run.work),
            prompt,
        ]
        return Launch(argv=argv, env={"CODEX_HOME": str(run.home / ".codex")})

    def cleanup(self, run: RunDir) -> None:
        auth = run.home / ".codex" / AUTH
        if auth.is_symlink():
            auth.unlink()
        elif auth.exists():
            # 跑的时候刷新过：本机那份已作废，把新的写回去
            log.warning("Codex 跑的时候刷新了令牌，新的 auth.json 写回 %s", CODEX_HOME)
            tmp = CODEX_HOME / f".{AUTH}.bench"
            shutil.copy2(auth, tmp)
            os.replace(tmp, CODEX_HOME / AUTH)
            auth.unlink()

    def parse(self, run: RunDir, arm: Arm) -> Trajectory:
        traj = Trajectory()
        for t, ev in stdout_events(run.raw):
            kind = ev.get("type")
            if kind == "item.completed":
                _item(traj, t, as_dict(ev.get("item")))
            elif kind == "turn.completed":
                _add_usage(traj.usage, as_dict(ev.get("usage")))
            elif kind in ("turn.failed", "error"):
                traj.problems.append(f"Codex 报错：{clip(json.dumps(ev, ensure_ascii=False), 300)}")
        rollout = _rollout(run)
        if rollout is None:
            traj.problems.append("没找到 Codex 的会话记录（rollout），核对不了加载了什么")
            return traj
        _from_rollout(traj, rollout, arm.skill(run) is not None)
        return traj


def _item(traj: Trajectory, t: float | None, it: dict[str, object]) -> None:
    kind = str(it.get("type"))
    if kind == "agent_message":
        traj.answer = str(it.get("text", ""))
        traj.steps.append(Step(t, "text", output=clip(traj.answer)))
    elif kind == "reasoning":
        traj.steps.append(Step(t, "thinking", output=clip(str(it.get("text", "")))))
    elif kind == "command_execution":
        code = it.get("exit_code")
        traj.steps.append(
            Step(
                t,
                "tool",
                "shell",
                clip(str(it.get("command", ""))),
                clip(str(it.get("aggregated_output", ""))),
                error=code not in (0, None),
            )
        )
    elif kind == "mcp_tool_call":
        content = as_dict(it.get("result")).get("content")
        parts = as_dicts(content)
        texts = " ".join(str(c.get("text", "")) for c in parts if c.get("type") == "text")
        images = sum(1 for c in parts if c.get("type") == "image")
        name = f"{it.get('server')}.{it.get('tool')}"
        traj.steps.append(
            Step(
                t,
                "tool",
                name,
                clip(str(it.get("arguments", ""))),
                clip(texts),
                [f"{name} 返回的图"] * images,
                error=bool(it.get("error")) or it.get("status") != "completed",
            )
        )
    else:
        if "agent" in kind or "collab" in kind:
            traj.problems.append(f"派了子 agent（{kind}）")
        traj.steps.append(Step(t, "tool", kind, clip(json.dumps(it, ensure_ascii=False), 300)))


def _add_usage(u: Usage, usage: dict[str, object]) -> None:
    """Codex 的 input_tokens 含缓存读；这里拆开，input 只记没命中缓存的部分。"""
    total_in = count(usage.get("input_tokens"))
    cached = count(usage.get("cached_input_tokens"))
    u.input += total_in - cached
    u.cache_read += cached
    u.cache_write += count(usage.get("cache_write_input_tokens"))
    u.output += count(usage.get("output_tokens"))
    u.reasoning = (u.reasoning or 0) + count(usage.get("reasoning_output_tokens"))
    u.note = "reasoning 是 Codex 报的 reasoning_output_tokens，已含在 output 里"


def _rollout(run: RunDir) -> list[dict[str, object]] | None:
    found = sorted((run.home / ".codex" / "sessions").rglob("rollout-*.jsonl"))
    if not found:
        return None
    lines = found[-1].read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def _from_rollout(traj: Trajectory, rollout: list[dict[str, object]], with_vidoc: bool) -> None:
    """模型和档位以会话记录为准；核对加载了哪些 skill、有没有读进用户的全局 AGENTS.md；
    交给模型的图以会话记录里的 input_image 为准，--json 里没单列的另记一步。"""
    text = "\n".join(json.dumps(r, ensure_ascii=False) for r in rollout)
    for r in rollout:
        p = as_dict(r.get("payload"))
        if r.get("type") == "turn_context":
            traj.model = f"{p.get('model')}（effort {p.get('effort')}）"
            break
    skills = sorted(set(re.findall(r"\\n- ([\w:.-]+): ", text)))
    traj.loaded = {
        "skills": [s for s in skills if not s.startswith("mcp__")],
        "apps": [s for s in skills if s.startswith("mcp__")],
    }
    if with_vidoc and "vidoc" not in traj.loaded["skills"]:
        traj.problems.append("装 vidoc 的组里没有 vidoc skill")
    if not with_vidoc and "vidoc" in traj.loaded["skills"]:
        traj.problems.append("不装 vidoc 的组里出现了 vidoc skill")
    marker = _agents_md_marker()
    if marker and marker in text:
        traj.problems.append("读进了用户的全局 AGENTS.md")
    shown = sum(len(s.images) for s in traj.steps)
    extra = text.count('"input_image"') - shown
    if extra > 0:
        traj.steps.append(
            Step(None, "tool", "会话记录里另有交给模型的图", images=["内联图片"] * extra)
        )


def _agents_md_marker() -> str:
    """用户全局 AGENTS.md 里第一行像样的正文，用来核对它有没有被读进来。"""
    path = CODEX_HOME / "AGENTS.md"
    if not path.exists():
        return ""
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if len(line) >= 12 and not line.startswith(("#", "<!--", "@")):
            return json.dumps(line, ensure_ascii=False)[1:-1]
    return ""


def _expires_at(auth: Path) -> float:
    """访问令牌（JWT）里的到期时间。只读 exp 这一个字段，不打印令牌。"""
    try:
        token = json.loads(auth.read_text())["tokens"]["access_token"]
        payload = token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        return float(json.loads(base64.urlsafe_b64decode(payload))["exp"])
    except (OSError, KeyError, IndexError, ValueError) as e:
        raise RuntimeError(f"读不出 {auth} 里访问令牌的到期时间：{type(e).__name__}") from e
