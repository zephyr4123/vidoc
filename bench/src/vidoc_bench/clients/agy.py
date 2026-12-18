"""c 组：Antigravity CLI（agy）+ Gemini 4 Neon，xhigh。

HOME 指到这次运行里，本机的全局规则、skill、插件、记忆都读不到；登录把令牌文件软链过来（agy 认
~/.gemini/antigravity-cli/ 下的令牌文件，不看钥匙串）。agy 写令牌时会把软链换成自己的文件，本机那份
不动；收尾时这份令牌删掉，不跟着结果归档。
vidoc 的 skill 在 ~/.gemini/config/skills.json 里登记：软链进 ~/.gemini/config/skills/ 的 skill
只有描述生效、读不到正文（架构文档 1.2）。
"""

import json
import re
import shutil
from pathlib import Path

from vidoc_bench.clients.base import Launch
from vidoc_bench.env.arm import Arm
from vidoc_bench.env.layout import RunDir
from vidoc_bench.record import Step, Trajectory, Usage, as_dict, clip, count, stdout_events

MODEL = "gemini-4-neon-xhigh"
VIEWERS = {"read_file", "view_file"}
IMAGE = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}
MEDIA = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v", ".mp3", ".wav", ".m4a", ".aac", ".flac"}
TOKEN = Path(".gemini") / "antigravity-cli" / "antigravity-oauth-token"


class Agy:
    name = "agy"
    state: tuple[str, ...] = ("home/.gemini",)
    warm: tuple[str, ...] = ()

    def preflight(self) -> None:
        if not (Path.home() / TOKEN).exists():
            raise RuntimeError(f"本机没有 ~/{TOKEN}，agy 没登录")

    def prepare(self, run: RunDir, arm: Arm) -> None:
        token = run.home / TOKEN
        token.parent.mkdir(mode=0o700, parents=True)
        token.symlink_to(Path.home() / TOKEN)
        skill = arm.skill(run)
        if skill is not None:
            config = run.home / ".gemini" / "config"
            config.mkdir(mode=0o700, parents=True)
            entries = {"entries": [{"path": str(skill.parent)}]}
            (config / "skills.json").write_text(json.dumps(entries))

    def launch(self, run: RunDir, arm: Arm, prompt: str) -> Launch:
        agy = shutil.which("agy")
        if agy is None:
            raise RuntimeError("本机找不到 agy")
        argv = [
            agy,
            "-p",
            prompt,
            "--output-format",
            "stream-json",
            "--model",
            MODEL,
            "--dangerously-skip-permissions",
        ]
        return Launch(argv=argv, env={})

    def cleanup(self, run: RunDir) -> None:
        token = run.home / TOKEN
        if token.is_symlink() or token.exists():
            token.unlink()

    def parse(self, run: RunDir, arm: Arm) -> Trajectory:
        traj = Trajectory()
        texts: dict[int, list[str]] = {}
        for t, ev in stdout_events(run.raw):
            kind = ev.get("event")
            if kind == "init":
                init = as_dict(ev.get("init"))
                traj.model = str(init.get("model", ""))
                tools = init.get("tools")
                traj.loaded = {"tools": sorted(map(str, tools)) if isinstance(tools, list) else []}
            elif kind == "step_update":
                _step(traj, t, as_dict(ev.get("step_update")), texts)
            elif kind == "result":
                result = as_dict(ev.get("result"))
                traj.answer = str(result.get("response", ""))
                if result.get("status") != "SUCCESS":
                    traj.problems.append(f"agy 结束状态 {result.get('status')}")
                u = as_dict(result.get("usage"))
                traj.usage = Usage(
                    input=count(u.get("input_tokens")),
                    cache_read=count(u.get("cache_read_tokens")),
                    output=count(u.get("output_tokens")),
                    reasoning=count(u.get("thinking_tokens")),
                    note="reasoning 是 thinking_tokens，含在 output 里（total = input + output）；"
                    "不报缓存写入",
                )
        if not traj.answer:
            traj.problems.append("没有 result 事件，没拿到最终回答")
        return traj


def _step(
    traj: Trajectory, t: float | None, su: dict[str, object], texts: dict[int, list[str]]
) -> None:
    index = count(su.get("step_index"))
    kind = su.get("step_type")
    if su.get("state") == "ACTIVE":
        delta = su.get("text_delta")
        if kind == "agent_response" and isinstance(delta, str):
            texts.setdefault(index, []).append(delta)
        return
    if kind == "agent_response":
        delta = su.get("text_delta")
        text = "".join(texts.pop(index, [])) + (delta if isinstance(delta, str) else "")
        if text.strip():
            traj.steps.append(Step(t, "text", output=clip(text)))
    elif kind == "tool":
        info = as_dict(su.get("tool_info"))
        params = as_dict(info.get("parameters"))
        name = str(su.get("tool_name", ""))
        output = str(info.get("output", ""))
        # 只有读文件、看文件才把内容交给模型；别的工具参数里出现图片、视频路径不算
        paths = [str(v) for v in params.values() if isinstance(v, str)] if name in VIEWERS else []
        traj.steps.append(
            Step(
                t,
                "tool",
                name,
                clip(json.dumps(params, ensure_ascii=False)),
                clip(output),
                images=[p for p in paths if Path(p).suffix.lower() in IMAGE],
                media=[p for p in paths if Path(p).suffix.lower() in MEDIA],
                error=su.get("state") != "DONE" or _exit_code(output) not in (0, None),
            )
        )
        if "subagent" in name:
            traj.problems.append(f"派了子 agent（{name}）")


def _exit_code(output: str) -> int | None:
    m = re.search(r"Command exited with code (-?\d+)", output)
    return int(m.group(1)) if m else None
