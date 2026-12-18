"""b 组：Codex + GPT-6.3 Astra，effort ultra。

CODEX_HOME 指到这次的 HOME 里，本机的 AGENTS.md、config.toml、插件、hooks、skill 都读不到；
登录把 auth.json 软链过来。Codex 只在访问令牌到期前 5 分钟内刷新，刷新时写新文件再改名，
旧令牌随即作废（refresh_token_reused）：所以开跑前要求令牌还有足够时间；万一跑的时候刷新了，
收尾时把新的 auth.json 写回本机，本机的登录接着用。

轨迹以 --json 为主（命令、MCP、回答、推理）。Codex 把工具调用包在 exec 脚本里，view_image 和
失败的脚本在 --json 里没有事件，从会话记录（rollout）补：时间按会话记录的绝对时间对齐到开跑时刻。
"""

import base64
import json
import logging
import os
import re
import shutil
import time
from datetime import datetime
from pathlib import Path

from vidoc_bench.clients.base import Launch
from vidoc_bench.env.arm import Arm
from vidoc_bench.env.layout import RunDir
from vidoc_bench.record import (
    Step,
    Trajectory,
    Usage,
    as_dict,
    clip,
    content_parts,
    count,
    read_jsonl,
    stdout_events,
)

log = logging.getLogger(__name__)

MODEL = "gpt-6.3-astra"
EFFORT = "ultra"
CODEX_HOME = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))
AUTH = "auth.json"
MIN_TOKEN_HOURS = 3
# 开跑时用户全局 AGENTS.md 的暗号：核对有没有被读进来，重读时按当时的
HOST_MARKER = "host-agents-md-marker.txt"


class Codex:
    name = "codex"
    state: tuple[str, ...] = ("home/.codex",)
    scratch: tuple[str, ...] = ()
    warm: tuple[str, ...] = (
        "home/.codex/plugins/cache",
        "home/.codex/cache",
        "home/.codex/models_cache.json",
    )

    def preflight(self) -> None:
        _binary()
        left = (_expires_at(CODEX_HOME / AUTH) - time.time()) / 3600
        if left < MIN_TOKEN_HOURS:
            raise RuntimeError(
                f"Codex 的访问令牌只剩 {left:.1f} 小时，跑的时候会刷新、把本机登录作废；"
                "先在本机跑一条 codex 命令（如 codex exec 'hi'）续上再来"
            )

    def prepare(self, run: RunDir, arm: Arm) -> None:
        (run.raw / HOST_MARKER).write_text(_agents_md_marker(), encoding="utf-8")
        home = run.home / ".codex"
        home.mkdir(mode=0o700)
        (home / AUTH).symlink_to(CODEX_HOME / AUTH)
        skill = arm.skill(run)
        if skill is not None:
            skills = run.home / ".agents" / "skills"
            skills.mkdir(parents=True)
            (skills / "vidoc").symlink_to(skill)

    def launch(self, run: RunDir, arm: Arm, prompt: str) -> Launch:
        argv = [
            _binary(),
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
        completed = False
        for t, ev in stdout_events(run.stdout, run.times):
            kind = ev.get("type")
            if kind == "item.completed":
                _item(traj, t, as_dict(ev.get("item")))
            elif kind == "turn.completed":
                completed = True
                _add_usage(traj.usage, as_dict(ev.get("usage")))
            elif kind in ("turn.failed", "error"):
                traj.problems.append(f"Codex 报错：{clip(json.dumps(ev, ensure_ascii=False), 300)}")
        found = sorted((run.home / ".codex" / "sessions").rglob("rollout-*.jsonl"))
        if not found:
            traj.problems.append(
                "没找到 Codex 的会话记录（rollout），核对不了加载了什么、看了哪些图"
            )
            return traj
        rollout, bad = read_jsonl(found[-1])
        if bad:
            traj.problems.append(f"Codex 的会话记录有 {bad} 行读不出")
        started = float(json.loads(run.facts.read_text(encoding="utf-8"))["started_epoch"])
        _from_rollout(traj, rollout, started, completed)
        marker_file = run.raw / HOST_MARKER
        marker = (
            marker_file.read_text(encoding="utf-8") if marker_file.exists() else _agents_md_marker()
        )
        if marker and any(marker in json.dumps(r, ensure_ascii=False) for r in rollout):
            traj.problems.append("读进了用户的全局 AGENTS.md")
        traj.steps.sort(key=lambda s: (s.t is None, s.t or 0.0))
        return traj


def _binary() -> str:
    codex = shutil.which("codex")
    if codex is None:
        raise RuntimeError("本机找不到 codex")
    return codex


def _item(traj: Trajectory, t: float | None, it: dict[str, object]) -> None:
    kind = str(it.get("type"))
    if kind == "agent_message":
        traj.answer = str(it.get("text", ""))  # 会话记录里有 task_complete 时以它为准
        traj.steps.append(Step(t, "text", output=clip(traj.answer)))
    elif kind == "error":
        traj.problems.append(f"Codex 报错：{clip(str(it.get('message', '')), 300)}")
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
        text, images = content_parts(as_dict(it.get("result")).get("content"))
        args = as_dict(it.get("arguments"))
        # 自带的看视频工具（video-tool 插件）：把视频交给模型侧的工具去看，和 agy 整段读视频同一类
        native = str(it.get("tool", "")).startswith("video_understanding.video_view")
        traj.steps.append(
            Step(
                t,
                "tool",
                f"{it.get('server')}.{it.get('tool')}",
                clip(json.dumps(args, ensure_ascii=False)),
                clip(text),
                [""] * images,  # 工具直接返回的图，没有路径
                [str(args.get("source_ref") or args.get("path") or "")] if native else [],
                error=bool(it.get("error")) or it.get("status") != "completed",
            )
        )
    else:
        if "agent" in kind or "collab" in kind:
            traj.problems.append(f"派了子 agent（{kind}）")
        traj.steps.append(Step(t, "tool", kind, clip(json.dumps(it, ensure_ascii=False), 300)))


def _attach_images(
    traj: Trajectory, lo: float | None, hi: float | None, missing: int, script: str
) -> None:
    """一次调用交给模型的图比 ImageView 事件多：多出来的是脚本里 MCP 工具直接返回的（如自带的
    video_understanding.video_view），--json 里 MCP 的结果常不带图。补到同一时段的 MCP 那一步上
    （扣掉它已经带着的），找不到就把这次调用另记一步。"""
    inside = (
        []
        if lo is None or hi is None
        else [
            s
            for s in traj.steps
            if s.kind == "tool" and "." in s.tool and s.t is not None and lo <= s.t <= hi + 1
        ]
    )
    extra = missing - sum(len(s.images) for s in inside)
    if extra <= 0:
        return
    if inside:
        inside[-1].images += [""] * extra
    else:
        traj.steps.append(Step(hi, "tool", "exec", clip(script), images=[""] * extra))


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


# 额度窗口按分钟认，名字和 Claude 报的一致
_WINDOWS = {300: "five_hour", 10080: "seven_day"}


def _from_rollout(
    traj: Trajectory, rollout: list[dict[str, object]], started: float, completed: bool
) -> None:
    """从会话记录取：模型和档位、加载了哪些 skill、实际用的工具接口；补上 --json 里没有的
    看图和失败的脚本；最终回答；没有 turn.completed 时的用量。最后核对图的张数对不对得上。"""
    text = "\n".join(json.dumps(r, ensure_ascii=False) for r in rollout)
    skills = sorted(set(re.findall(r"\\n- ([\w:.-]+): ", text)))
    calls: dict[str, str] = {}
    interfaces: set[str] = set()
    given = 0  # 会话记录里交给模型的图
    opened: dict[str, float | None] = {}  # 每次调用开始的时间
    viewed: dict[str, int] = {}  # 调用期间 ImageView 事件认出的图
    current = ""
    gaps: list[tuple[float | None, float | None, int, str]] = []
    last_usage: dict[str, object] = {}
    for r in rollout:
        p = as_dict(r.get("payload"))
        kind = p.get("type")
        if r.get("type") == "turn_context" and not traj.model:
            traj.model = f"{p.get('model')}（effort {p.get('effort')}）"
        elif kind in ("custom_tool_call", "function_call"):
            current = str(p.get("call_id"))
            calls[current] = str(p.get("input") or p.get("arguments") or "")
            opened[current], viewed[current] = _at(r, started), 0
            interfaces.add(f"{kind}:{p.get('name')}")
        elif kind in ("custom_tool_call_output", "function_call_output"):
            out, images = _output_parts(p.get("output"))
            given += images
            cid = str(p.get("call_id"))
            missing = images - viewed.pop(cid, 0)
            if missing > 0:
                gaps.append((opened.get(cid), _at(r, started), missing, calls.get(cid, "")))
            if out.startswith("Script failed"):
                step = Step(
                    _at(r, started), "tool", "exec", clip(calls.get(str(p.get("call_id")), ""))
                )
                step.output, step.error = clip(out), True
                traj.steps.append(step)
        elif kind == "item_completed":
            item = as_dict(p.get("item"))
            if item.get("type") == "ImageView":
                viewed[current] = viewed.get(current, 0) + 1
                path = str(item.get("path", ""))
                traj.steps.append(Step(_at(r, started), "tool", "view_image", path, images=[path]))
        elif kind == "token_count":
            last_usage = as_dict(as_dict(p.get("info")).get("total_token_usage")) or last_usage
            limits = as_dict(p.get("rate_limits"))
            for key in ("primary", "secondary"):
                w = as_dict(limits.get(key))
                used, minutes = w.get("used_percent"), count(w.get("window_minutes"))
                if isinstance(used, int | float):
                    traj.quota_seen(_WINDOWS.get(minutes, f"{minutes}_min"), float(used))
        elif kind == "task_complete":
            traj.answer = str(p.get("last_agent_message") or "")
    traj.loaded = {
        "skills": [s for s in skills if not s.startswith("mcp__")],
        "apps": [s for s in skills if s.startswith("mcp__")],
        "tool_interfaces": sorted(interfaces),
    }
    if not any(":" in name for name in traj.loaded["skills"]):
        # 插件自带的 skill（写成 插件:skill，含教用 video_understanding 的 video-tool）启动时
        # 偶尔整批没加载上，原因没查到；同一题两组的条件就不一样了，标出来
        traj.problems.append("这次没加载上插件自带的 skill（如 video-tool）")
    for lo, hi, missing, script in gaps:
        _attach_images(traj, lo, hi, missing, script)
    if not completed and last_usage:
        _add_usage(traj.usage, last_usage)
        traj.usage.note += "；没有 turn.completed，取会话记录最后一条 token_count"
    shown = sum(len(s.images) for s in traj.steps)
    if given != shown:
        traj.problems.append(f"会话记录里交给模型的图 {given} 张，轨迹里认出 {shown} 张")


def _output_parts(output: object) -> tuple[str, int]:
    """会话记录里工具输出的内容块是 input_text / input_image，或者直接是字符串。"""
    if isinstance(output, str):
        return output, 0
    blocks = [b for b in output if isinstance(b, dict)] if isinstance(output, list) else []
    text = "".join(str(b.get("text", "")) for b in blocks if b.get("type") == "input_text")
    return text, sum(1 for b in blocks if b.get("type") == "input_image")


def _at(record: dict[str, object], started: float) -> float | None:
    """会话记录的绝对时间 → 距开跑的秒数（和 stdout.times 同一个原点）。"""
    try:
        return round(datetime.fromisoformat(str(record.get("timestamp"))).timestamp() - started, 3)
    except ValueError:
        return None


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
