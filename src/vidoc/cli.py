"""命令入口。"""

import argparse
import logging
import sys
from pathlib import Path

from vidoc import contract_io, pipeline
from vidoc.split.probe.contract import UnsupportedInput
from vidoc.watch.index import contract as index_contract
from vidoc.watch.replay import contract as replay_contract


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="vidoc", description="把视频拆成按秒归属的画面，帮 AI 看懂视频"
    )
    sub = parser.add_subparsers(dest="command", required=True)
    for name, help_text in [
        ("prepare", "取材、取帧、拼图、地图：产出主线图、补充图和给 AI 的 README.md"),
        ("replay", "在 prepare 之上，把 AI 看到的格子拼回视频，和原视频并排对比"),
    ]:
        p = sub.add_parser(name, help=help_text)
        p.add_argument("video", type=Path, help="本地 MP4 文件")
        p.add_argument("--workdir", type=Path, help="作业目录，默认放在用户缓存目录下")
        p.add_argument(
            "--budget", type=int, default=pipeline.DEFAULT_BUDGET,
            help=f"两张保留帧之间允许没被看到的新增信息量（字节），默认 {pipeline.DEFAULT_BUDGET}",
        )  # fmt: skip
        p.add_argument("-v", "--verbose", action="store_true", help="打印每一步的日志")
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    until = "index" if args.command == "prepare" else "replay"
    try:
        workdir = pipeline.run(args.video, args.workdir, args.budget, until)
    except UnsupportedInput as e:
        print(f"输入不符合要求：{e}", file=sys.stderr)
        return 2
    except contract_io.ContractError as e:
        print(f"作业目录有问题：{e}", file=sys.stderr)
        return 3
    print(f"作业目录：{workdir}")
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


if __name__ == "__main__":
    sys.exit(main())
