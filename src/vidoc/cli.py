"""命令入口：vidoc 的一切操作都从这里进，人和 agent 用同一套命令。

程序、依赖、产物都在全局唯一的 ~/.vidoc/ 里（见 workspace）；处理流程见 pipeline。
命令不交互：会删东西的批量操作必须显式确认（--yes），出错时退出码非 0、原因写在 stderr。
"""

import argparse
import logging
import subprocess
import sys
from pathlib import Path

from vidoc import contract_io, pipeline, workspace
from vidoc.split.probe import contract as probe_contract
from vidoc.split.probe.contract import UnsupportedInput
from vidoc.timeline.ids import timestamp
from vidoc.watch.grid import contract as grid_contract
from vidoc.watch.index import contract as index_contract
from vidoc.watch.replay import contract as replay_contract


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="vidoc",
        description="把视频拆成按秒归属的缩略图和一份地图，帮 AI 又快又省地看懂视频。"
        "程序和产物都在 ~/.vidoc/ 里。",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    for name, help_text in [
        ("prepare", "处理一个视频：产出主线图、补充图和给 AI 的地图 README.md"),
        ("replay", "在 prepare 之上，把 AI 看到的格子拼回视频，和原视频并排对比（验证用）"),
    ]:
        p = sub.add_parser(name, help=help_text)
        p.add_argument("video", type=Path, help="本地 MP4 文件")
        p.add_argument(
            "--budget", type=int, default=pipeline.DEFAULT_BUDGET,
            help=f"两张保留帧之间允许没被看到的新增信息量（字节），默认 {pipeline.DEFAULT_BUDGET}",
        )  # fmt: skip
        p.add_argument("-v", "--verbose", action="store_true", help="打印每一步的日志")
    sub.add_parser("list", help="列出处理过的视频：原视频、时长、图和 token、占用、地图在哪")
    rm = sub.add_parser("rm", help="删掉指定视频的产物，名字见 vidoc list；原视频不动")
    rm.add_argument("names", nargs="+", metavar="NAME")
    clean = sub.add_parser("clean", help="删掉全部视频的产物；不加 --yes 只列出会删什么")
    clean.add_argument("--yes", action="store_true", help="确认删除")
    me = sub.add_parser(
        "self", help="vidoc 自己：update 升级，uninstall 卸载（删掉整个 ~/.vidoc/）"
    )
    me.add_argument("action", choices=["update", "uninstall"])
    me.add_argument("--yes", action="store_true", help="确认卸载")
    args = parser.parse_args(argv)

    root = workspace.home()
    match args.command:
        case "prepare" | "replay":
            return _process(root, args.video, args.budget, args.command, args.verbose)
        case "list":
            return _list(root)
        case "rm":
            return _rm(root, args.names)
        case "clean":
            return _clean(root, args.yes)
        case _:
            return _self(root, args.action, args.yes)


def _process(root: Path, video: Path, budget: int, command: str, verbose: bool) -> int:
    logging.basicConfig(
        level=logging.INFO if verbose else logging.WARNING,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    if not video.is_file():
        print(f"找不到视频文件：{video}", file=sys.stderr)
        return 2
    video = video.resolve()  # 地图里写原视频的绝对路径，换个目录也找得到
    fp = workspace.fingerprint(video)
    videos = root / workspace.VIDEOS
    videos.mkdir(parents=True, exist_ok=True)
    workdir = workspace.video_dir(videos, video.stem, fp)
    fresh = not workdir.exists()
    until = "index" if command == "prepare" else "replay"
    try:
        pipeline.run(video, fp, workdir, budget, until)
    except UnsupportedInput as e:
        if fresh and workdir.exists():
            workspace.remove(workdir)  # 不合格的输入不留下空目录
        print(f"输入不符合要求：{e}", file=sys.stderr)
        return 2
    except contract_io.ContractError as e:
        print(f"{e}\n删掉这个视频的产物后重跑：vidoc rm {workdir.name}", file=sys.stderr)
        return 3
    print(f"产物目录：{workdir}")
    print(f"给 AI 的入口：{workdir / index_contract.FILE}")
    if until == "replay":
        _summarize(workdir)
    return 0


def _summarize(workdir: Path) -> None:
    r = contract_io.read(workdir / replay_contract.FILE, replay_contract.Report)
    print(f"对比视频：{workdir / replay_contract.DIR / r.video}")
    print(f"帧：原视频 {r.frame_count}，主帧 {r.main_frames}，断点 {r.break_frames}")
    print(f"图：{r.sheets} 张，约 {r.tokens} token")
    kept, ai, main = r.ssim_kept, r.ssim_ai, r.ssim_ai_main_only
    print(
        f"相似度（SSIM 均值 / 最差 5%）：保留帧原图 {kept.mean:.3f} / {kept.p5:.3f}，"
        f"AI 看到的 {ai.mean:.3f} / {ai.p5:.3f}，只看主线图 {main.mean:.3f}"
    )
    print(f"最差时刻截图：{workdir / replay_contract.DIR}/worst_*.jpg")


def _list(root: Path) -> int:
    sized = [(d, workspace.size(d)) for d in workspace.video_dirs(root)]
    if not sized:
        print(f"还没有处理过视频（{root / workspace.VIDEOS} 下没有产物）")
        return 0
    print(f"{root / workspace.VIDEOS}：{len(sized)} 个视频，共占 {_mb(sum(s for _, s in sized))}")
    for d, size in sized:
        print()
        print(d.name)
        for line in _describe(d, size):
            print(f"  {line}")
    return 0


def _describe(video_dir: Path, size: int) -> list[str]:
    redo = f"删掉重跑：vidoc rm {video_dir.name}"
    try:
        source = contract_io.read(video_dir / probe_contract.FILE, probe_contract.Source)
    except FileNotFoundError:
        return [f"未完成，没有 {probe_contract.FILE}；{redo}", f"占用 {_mb(size)}"]
    except contract_io.ContractError as e:
        return [f"{e}", redo]
    facts = [f"时长 {timestamp(source.duration_ms)}"]
    try:
        sheets = contract_io.read(video_dir / grid_contract.FILE, grid_contract.Sheets)
        facts.append(f"主线图 {len(sheets.main)} 张 · 补充图 {len(sheets.extra)} 张")
        facts.append(f"约 {sheets.tokens} token")
    except FileNotFoundError:
        pass  # 还没拼图：下面会提示未完成
    except contract_io.ContractError as e:
        return [f"原视频：{source.path}", f"{e}", redo]
    facts.append(f"占用 {_mb(size)}")
    readme = video_dir / index_contract.FILE
    status = f"地图：{readme}" if readme.exists() else f"未完成：重跑 vidoc prepare {source.path}"
    return [f"原视频：{source.path}", " · ".join(facts), status]


def _rm(root: Path, names: list[str]) -> int:
    known = {d.name: d for d in workspace.video_dirs(root)}
    unknown = [n for n in names if n not in known]
    if unknown:
        print(f"没有这些视频：{'、'.join(unknown)}；一个都没删。", file=sys.stderr)
        print(f"现有的：{'、'.join(known) or '（没有）'}", file=sys.stderr)
        return 1
    for name in dict.fromkeys(names):
        workspace.remove(known[name])
        print(f"已删除 {known[name]}")
    return 0


def _clean(root: Path, yes: bool) -> int:
    sized = [(d, workspace.size(d)) for d in workspace.video_dirs(root)]
    if not sized:
        print("没有可删的产物")
        return 0
    total = _mb(sum(s for _, s in sized))
    if not yes:
        print(f"会删掉 {len(sized)} 个视频的产物，共 {total}（原视频不动）：")
        for d, _ in sized:
            print(f"  {d.name}")
        print("确认删除：vidoc clean --yes")
        return 1
    for d, _ in sized:
        workspace.remove(d)
    print(f"已删除 {len(sized)} 个视频的产物，释放 {total}")
    return 0


def _self(root: Path, action: str, yes: bool) -> int:
    """升级、卸载都交给装在 ~/.vidoc/ 里的 install.sh：安装逻辑只有那一份。"""
    installer = root / workspace.INSTALLER
    if not installer.is_file():
        print(f"vidoc 还没装到 {root}：在 vidoc 源码目录里运行 sh install.sh", file=sys.stderr)
        return 1
    if action == "uninstall" and not yes:
        dirs = workspace.video_dirs(root)
        stored = _mb(sum(workspace.size(d) for d in dirs))
        print(f"会删掉整个 {root}：程序、依赖，以及 {len(dirs)} 个视频的产物（{stored}）；")
        print("原视频不动。")
        print("还会从 shell 配置里去掉 vidoc 加的 PATH。确认卸载：vidoc self uninstall --yes")
        return 1
    return subprocess.run(["sh", str(installer), action], check=False).returncode


def _mb(size: int) -> str:
    return f"{size / (1 << 20):.1f} MB"


if __name__ == "__main__":
    sys.exit(main())
