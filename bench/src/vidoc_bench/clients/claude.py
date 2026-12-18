"""a 组：Claude Code + Opus 5.5，effort xhigh。

登录绑在用户现有的配置目录上：钥匙串按配置目录分条目，新目录读不到；Claude Code 按 HOME 找钥匙串。
所以沿用现有配置目录，把 ~/Library/Keychains 软链进这次的 HOME，不重新登录、不另生成令牌。
配置目录里用户的 skill、插件、hooks、CLAUDE.md、MCP、记忆用自带的开关关掉，
开头的 init 事件逐项核对。
不读用户级设置（--setting-sources 不含 user）时，用户级 skill 目录也一并不读；所以 vidoc 的 skill
放成项目级的：工作目录下 .claude/skills/vidoc。
"""

import json
import os
import shutil
import subprocess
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
    content_parts,
    count,
    stdout_events,
)

MODEL = "claude-opus-5-5"
EFFORT = "xhigh"
CONFIG_DIR = Path(os.environ.get("CLAUDE_CONFIG_DIR", Path.home() / ".claude"))
KEYCHAINS = Path.home() / "Library" / "Keychains"
SUBAGENT_TOOLS = {"Agent", "Task"}
# 开跑时用户配置目录里有哪些 skill：核对有没有漏进来，重读时按当时的名单
HOST_SKILLS = "host-user-skills.json"


class Claude:
    name = "claude"
    # 配置目录沿用本机的，不在这次的 HOME 里；cc-socks 是 Claude Code 在 /tmp 放消息 socket 的地方
    state: tuple[str, ...] = ("home/Library/Keychains", "shared-tmp/cc-socks")
    warm: tuple[str, ...] = ()

    def preflight(self) -> None:
        status = _status()
        if not status.get("loggedIn"):
            raise RuntimeError(f"Claude Code 在 {CONFIG_DIR} 下没登录，先在本机登录")

    def prepare(self, run: RunDir, arm: Arm) -> None:
        (run.raw / HOST_SKILLS).write_text(json.dumps(user_skills(), ensure_ascii=False))
        (run.home / "Library").mkdir(mode=0o700)
        (run.home / "Library" / "Keychains").symlink_to(KEYCHAINS)
        skill = arm.skill(run)
        if skill is not None:
            skills = run.work / ".claude" / "skills"
            skills.mkdir(parents=True)
            (skills / "vidoc").symlink_to(skill)

    def launch(self, run: RunDir, arm: Arm, prompt: str) -> Launch:
        claude = shutil.which("claude")
        if claude is None:
            raise RuntimeError("本机找不到 claude")
        argv = [
            claude,
            "-p",
            prompt,
            "--output-format",
            "stream-json",
            "--verbose",
            "--model",
            MODEL,
            "--effort",
            EFFORT,
            "--dangerously-skip-permissions",
            "--setting-sources",
            "project,local",  # 不读用户级设置和 skill：hooks、插件、env、权限
            "--strict-mcp-config",  # 不给 --mcp-config，就没有 MCP
            "--no-session-persistence",  # 会话不写进用户的配置目录，以实时输出为准
        ]
        env = {
            "CLAUDE_CONFIG_DIR": str(CONFIG_DIR),
            "CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1",
            "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
            "ENABLE_CLAUDEAI_MCP_SERVERS": "false",
            "CLAUDE_CODE_SKIP_PROMPT_HISTORY": "1",
            "DISABLE_AUTOUPDATER": "1",
        }
        return Launch(argv=argv, env=env)

    def cleanup(self, run: RunDir) -> None:
        link = run.home / "Library" / "Keychains"
        if link.is_symlink():
            link.unlink()

    def parse(self, run: RunDir, arm: Arm) -> Trajectory:
        traj = Trajectory()
        calls: dict[str, tuple[Step, dict[str, object]]] = {}
        per_message: dict[str, dict[str, object]] = {}  # 没有 result 事件时兜底用
        final = False
        for t, ev in stdout_events(run.stdout, run.times):
            kind = ev.get("type")
            if kind == "system" and ev.get("subtype") == "init":
                traj.model = str(ev.get("model", ""))
                traj.loaded = _loaded(ev)
            elif kind == "assistant":
                msg = as_dict(ev.get("message"))
                per_message[str(msg.get("id"))] = as_dict(msg.get("usage"))
                if ev.get("parent_tool_use_id"):
                    traj.problems.append("有子 agent 的输出")
                for block in as_dicts(msg.get("content")):
                    btype = block.get("type")
                    if btype == "tool_use":
                        given = as_dict(block.get("input"))
                        step = Step(
                            t,
                            "tool",
                            str(block.get("name")),
                            clip(json.dumps(given, ensure_ascii=False)),
                        )
                        calls[str(block.get("id"))] = (step, given)
                        traj.steps.append(step)
                        if block.get("name") in SUBAGENT_TOOLS:
                            traj.problems.append("派了子 agent")
                    elif btype == "text":
                        traj.steps.append(Step(t, "text", output=clip(str(block.get("text")))))
                    elif btype == "thinking":
                        traj.steps.append(
                            Step(t, "thinking", output=clip(str(block.get("thinking"))))
                        )
            elif kind == "user":
                for block in as_dicts(as_dict(ev.get("message")).get("content")):
                    if block.get("type") != "tool_result":
                        continue
                    found = calls.get(str(block.get("tool_use_id")))
                    if found is None:
                        continue
                    called, given = found
                    called.t = t  # 和另三家一样记做完的时刻
                    called.error = bool(block.get("is_error"))
                    text, images = content_parts(block.get("content"))
                    called.output = clip(text)
                    called.images = [str(given.get("file_path", ""))] * images
            elif kind == "rate_limit_event":
                windows = as_dict(as_dict(ev.get("rate_limit_info")).get("unifiedWindows"))
                for window, info in windows.items():
                    used = as_dict(info).get("utilization")  # 0–1
                    if isinstance(used, int | float):
                        traj.quota_seen(window, round(used * 100, 1))
            elif kind == "result":
                final = True
                traj.answer = str(ev.get("result", ""))
                traj.usage = _usage(as_dict(ev.get("modelUsage")))
                if ev.get("is_error") or ev.get("subtype") != "success":
                    traj.problems.append(
                        f"Claude Code 结束状态 {ev.get('subtype')}（{ev.get('terminal_reason')}）"
                    )
        if not final:
            traj.usage = _usage_from_messages(per_message)
        traj.problems += _check(traj.loaded, arm.skill(run) is not None, _host_skills(run))
        return traj


def user_skills() -> list[str]:
    """用户配置目录里的 skill 名字（取 SKILL.md 开头的 name，没有就用目录名）。"""
    names = []
    for skill_md in sorted((CONFIG_DIR / "skills").glob("*/SKILL.md")):
        name = skill_md.parent.name
        for line in skill_md.read_text(encoding="utf-8", errors="replace").splitlines()[1:20]:
            if line.startswith("name:"):
                name = line.split(":", 1)[1].strip().strip("'\"") or name
                break
        names.append(name)
    return names


def _status() -> dict[str, object]:
    claude = shutil.which("claude")
    if claude is None:
        raise RuntimeError("本机找不到 claude")
    env = os.environ | {"CLAUDE_CONFIG_DIR": str(CONFIG_DIR)}
    done = subprocess.run(
        [claude, "auth", "status"], capture_output=True, text=True, env=env, timeout=60, check=False
    )
    try:
        return as_dict(json.loads(done.stdout))
    except json.JSONDecodeError as e:
        raise RuntimeError(
            f"claude auth status 输出读不懂：{clip(done.stdout + done.stderr)}"
        ) from e


def _loaded(init: dict[str, object]) -> dict[str, list[str]]:
    def names(key: str) -> list[str]:
        items = init.get(key) or []
        if not isinstance(items, list):
            return []
        # 插件记来源（名字@builtin 是 Claude Code 自带的），别的记名字
        field = "source" if key == "plugins" else "name"
        return sorted(str(i.get(field) if isinstance(i, dict) else i) for i in items)

    return {
        k: names(k)
        for k in ("tools", "mcp_servers", "plugins", "skills", "slash_commands", "agents")
    }


def _host_skills(run: RunDir) -> list[str]:
    """开跑时记下的用户 skill 名单；早先的结果没记，退回读本机现在的。"""
    path = run.raw / HOST_SKILLS
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else user_skills()


def _check(loaded: dict[str, list[str]], with_vidoc: bool, host_skills: list[str]) -> list[str]:
    """Claude 独有的核对：用户配置目录里的东西有没有关干净。
    vidoc skill 在不在由 runner 统一核对。"""
    problems = []
    if not loaded:
        return ["没读到 init 事件，核对不了加载了什么"]
    if loaded.get("mcp_servers"):
        problems.append(f"加载了 MCP：{loaded['mcp_servers']}")
    extra = [p for p in loaded.get("plugins", []) if not p.endswith("@builtin")]
    if extra:
        problems.append(f"加载了不是自带的插件：{extra}")
    offered = set(loaded.get("skills", [])) | set(loaded.get("slash_commands", []))
    leaked = sorted((offered & set(host_skills)) - ({"vidoc"} if with_vidoc else set()))
    if leaked:
        problems.append(f"用户的 skill 没关掉：{leaked}")
    return problems


def _usage(model_usage: dict[str, object]) -> Usage:
    u = Usage(note="reasoning 是 thinkingTokens，按 Anthropic 的口径含在 output 里")
    u.reasoning = 0
    for per_model in model_usage.values():
        m = as_dict(per_model)
        u.input += count(m.get("inputTokens"))
        u.output += count(m.get("outputTokens"))
        u.cache_read += count(m.get("cacheReadInputTokens"))
        u.cache_write += count(m.get("cacheCreationInputTokens"))
        u.reasoning += count(m.get("thinkingTokens"))
    return u


def _usage_from_messages(per_message: dict[str, dict[str, object]]) -> Usage:
    """没有 result 事件（超时被结束、崩溃）：按每条消息最后一次报的用量累加。
    输入和缓存是准的；output 是流式中途的快照，偏少，推理不单列。"""
    u = Usage(note="没有 result 事件：按每条消息累加，output 偏少，推理不单列")
    for m in per_message.values():
        u.input += count(m.get("input_tokens"))
        u.output += count(m.get("output_tokens"))
        u.cache_read += count(m.get("cache_read_input_tokens"))
        u.cache_write += count(m.get("cache_creation_input_tokens"))
    return u
