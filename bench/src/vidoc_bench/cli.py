"""命令行：冒烟（smoke，单跑一格）、一轮（round，各家各一条线同时跑）、报告（report）、
对着原始记录重读（reparse）。

lane 是 round 起的单条线，一般不直接用。
"""

import argparse
import json
import logging
import sys
from pathlib import Path

from vidoc_bench import report, runner, schedule, task
from vidoc_bench.clients import CLIENTS
from vidoc_bench.env.arm import ARMS
from vidoc_bench.env.layout import RESULTS_ROOT, RUNS_ROOT, RunDir

ROUND_TIMEOUT = 3600  # 秒；超时算没答出来，不从结果里剔除


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vidoc-bench")
    parser.add_argument("-v", "--verbose", action="store_true")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("smoke", help="单跑一格：一家、一组、一道题")
    p.add_argument(
        "--task",
        choices=task.names(),
        default="smoke",
        help="smoke 问颜色；probe 让 agent 跑一条命令核对 PATH；其余是 tasks/ 里的题",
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

    for name, help_ in (("round", "一轮：每家一条线同时跑"), ("lane", "单条线（round 起的）")):
        q = sub.add_parser(name, help=help_)
        if name == "round":
            q.add_argument("round_name", help="轮次名，结果在 results/<轮次>/")
            q.add_argument("--clients", nargs="+", choices=sorted(CLIENTS), default=sorted(CLIENTS))
        else:
            q.add_argument("--client", choices=sorted(CLIENTS), required=True)
            q.add_argument("--results-root", type=Path, required=True)
        q.add_argument("--tasks", nargs="+", choices=task.names(), required=True)
        q.add_argument("--arms", nargs="+", choices=sorted(ARMS), default=["plain", "vidoc"])
        q.add_argument("--timeout", type=int, default=ROUND_TIMEOUT, help="秒，超时算没答出来")

    w = sub.add_parser("report", help="一轮的报告，写成 results/<轮次>/report.md")
    w.add_argument("round_name")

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
            task.load(args.task),
            args.runs_root,
            args.results_root,
            args.timeout,
        )
        print(dest)
        return 0
    if args.command == "round":
        root = RESULTS_ROOT / args.round_name
        return schedule.round_(args.clients, args.tasks, args.arms, root, args.timeout)
    if args.command == "lane":
        tasks = [task.load(t) for t in args.tasks]
        arms = [ARMS[a] for a in args.arms]
        failed = schedule.lane(CLIENTS[args.client], tasks, arms, args.results_root, args.timeout)
        return 1 if failed else 0
    if args.command == "report":
        print(report.write(RESULTS_ROOT / args.round_name))
        return 0
    run = RunDir(args.result)
    facts = json.loads(run.facts.read_text(encoding="utf-8"))
    runner.summarize(CLIENTS[facts["client"]], ARMS[facts["arm"]], run)
    print(run.summary)
    return 0


if __name__ == "__main__":
    sys.exit(main())
