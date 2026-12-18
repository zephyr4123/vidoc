"""命令行：现在只有冒烟（smoke，含环境探针）和对着原始记录重读（reparse）；正式横评的调度还没做。"""

import argparse
import json
import logging
import sys
from pathlib import Path

from vidoc_bench import runner
from vidoc_bench.clients import CLIENTS
from vidoc_bench.env.arm import ARMS
from vidoc_bench.env.layout import RESULTS_ROOT, RUNS_ROOT, RunDir
from vidoc_bench.task import TASKS


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vidoc-bench")
    parser.add_argument("-v", "--verbose", action="store_true")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("smoke", help="用 4 秒合成视频跑通一个组合的一组")
    p.add_argument(
        "--task",
        choices=sorted(TASKS),
        default="smoke",
        help="smoke 问颜色；probe 让 agent 跑一条命令，核对各家实际拿到的 PATH",
    )
    p.add_argument("--client", choices=sorted(CLIENTS), required=True)
    p.add_argument("--arm", choices=sorted(ARMS), required=True)
    p.add_argument("--timeout", type=int, default=600, help="秒，超时算没答出来")
    p.add_argument("--runs-root", type=Path, default=RUNS_ROOT)
    p.add_argument(
        "--results-root",
        type=Path,
        default=RESULTS_ROOT,
        help="归档到 <这里>/<题目>/<家>-<组>-<编号>/；一轮一个目录时指到 results/<轮次>",
    )

    r = sub.add_parser("reparse", help="对着归档的原始记录重读，重写统一格式和汇总")
    r.add_argument("result", type=Path)

    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        format="%(asctime)s %(levelname)s %(name)s %(message)s" if args.verbose else "%(message)s",
    )
    if args.command == "smoke":
        dest = runner.run_once(
            CLIENTS[args.client],
            ARMS[args.arm],
            TASKS[args.task](),
            args.runs_root,
            args.results_root,
            args.timeout,
        )
        print(dest)
        return 0
    run = RunDir(args.result)
    facts = json.loads(run.facts.read_text(encoding="utf-8"))
    runner.summarize(CLIENTS[facts["client"]], ARMS[facts["arm"]], run)
    print(run.summary)
    return 0


if __name__ == "__main__":
    sys.exit(main())
