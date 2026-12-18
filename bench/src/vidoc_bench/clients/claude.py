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
    count,
    stdout_events,
)

MODEL = "claude-opus-5-5"
EFFORT = "xhigh"
CONFIG_DIR = Path(os.environ.get("CLAUDE_CONFIG_DIR", Path.home() / ".claude"))
KEYCHAINS = Path.home() / "Library" / "Keychains"
SUBAGENT_TOOLS = {"Agent", "Task"}


class Claude:
    name = "claude"
    # 配置目录沿用本机的，不在这次的 HOME 里
    state: tuple[str, ...] = ("home/Library/Keychains",)
    warm: tuple[str, ...] = ()

    def preflight(self) -> None:
        status = _status()
        if not status.get("loggedIn"):
            raise RuntimeError(f"Claude Code 在 {CONFIG_DIR} 下没登录，先在本机登录")

    def prepare(self, run: RunDir, arm: Arm) -> None:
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
        calls: dict[str, Step] = {}
        for t, ev in stdout_events(run.raw):
            kind = ev.get("type")
            if kind == "system" and ev.get("subtype") == "init":
                traj.model = str(ev.get("model", ""))
                traj.loaded = _loaded(ev)
            elif kind == "assistant":
                msg = as_dict(ev.get("message"))
                if ev.get("parent_tool_use_id"):
                    traj.problems.append("有子 agent 的输出")
                for block in as_dicts(msg.get("content")):
                    btype = block.get("type")
                    if btype == "tool_use":
                        step = Step(
                            t,
                            "tool",
                            str(block.get("name")),
                            clip(json.dumps(block.get("input"), ensure_ascii=False)),
                        )
                        calls[str(block.get("id"))] = step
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
                    called = calls.get(str(block.get("tool_use_id")))
                    if called is None:
                        continue
                    called.error = bool(block.get("is_error"))
                    texts, images = _result_parts(block.get("content"))
                    called.output = clip(" ".join(texts))
                    if images:
                        source = as_dict(json.loads(_input_json(called)) if called.input else {})
                        called.images = [str(source.get("file_path", "内联图片"))] * images
            elif kind == "result":
                traj.answer = str(ev.get("result", ""))
                traj.usage = _usage(as_dict(ev.get("modelUsage")))
        traj.problems += _check(traj.loaded, arm.skill(run) is not None)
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


def _check(loaded: dict[str, list[str]], with_vidoc: bool) -> list[str]:
    problems = []
    if not loaded:
        return ["没读到 init 事件，核对不了加载了什么"]
    if loaded.get("mcp_servers"):
        problems.append(f"加载了 MCP：{loaded['mcp_servers']}")
    extra = [p for p in loaded.get("plugins", []) if not p.endswith("@builtin")]
    if extra:
        problems.append(f"加载了不是自带的插件：{extra}")
    offered = set(loaded.get("skills", [])) | set(loaded.get("slash_commands", []))
    mine = set(user_skills())
    leaked = sorted((offered & mine) - ({"vidoc"} if with_vidoc else set()))
    if leaked:
        problems.append(f"用户的 skill 没关掉：{leaked}")
    if with_vidoc and "vidoc" not in offered:
        problems.append("装 vidoc 的组里没有 vidoc skill")
    return problems


def _usage(model_usage: dict[str, object]) -> Usage:
    u = Usage(note="实时输出里没有单列 thinking token，含在 output 里")
    for per_model in model_usage.values():
        m = as_dict(per_model)
        u.input += count(m.get("inputTokens"))
        u.output += count(m.get("outputTokens"))
        u.cache_read += count(m.get("cacheReadInputTokens"))
        u.cache_write += count(m.get("cacheCreationInputTokens"))
    return u


def _result_parts(content: object) -> tuple[list[str], int]:
    if isinstance(content, str):
        return [content], 0
    texts, images = [], 0
    for item in as_dicts(content):
        if item.get("type") == "image":
            images += 1
        elif item.get("type") == "text":
            texts.append(str(item.get("text", "")))
    return texts, images


def _input_json(step: Step) -> str:
    """step.input 可能被截断过；截断的读不出路径就返回空对象。"""
    try:
        json.loads(step.input)
        return step.input
    except json.JSONDecodeError:
        return "{}"
