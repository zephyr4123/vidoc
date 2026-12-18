---
name: claims-need-benchmark
description: 对外文字只写 vidoc 做了什么，不写未经 benchmark 验证的效果（更快、更省、更准）
metadata:
  type: feedback
---

对外的文字（README、GitHub 仓库描述、命令帮助、SKILL.md）只描述 vidoc 做了什么、怎么用，不写"更快、更省、更准"一类效果。

**Why:** 截至 2026-12-15 没有公平的对照数据；已有的两次短视频对照（各跑一次）里，agent 自己用 ffmpeg 抽帧花的 token 更少，回答质量基本持平。用户决定效果一律以后续公平的 benchmark 为准。

第一轮横评 2026-12-18 跑完，结果在 `bench/results/r1/`（不进 git）。用户决定：依据结果写 README 和选演示，突出对 vidoc 有利的实测结果，不必面面俱到；README 里出现的数字必须来自实测。

**How to apply:** 写对外文字前检查有没有效果性的说法；确实要提效果时，引用 benchmark 的数据并注明测法。横评的设计与决策见 `docs/benchmark/design.md`，口径见架构文档决策一览第 13 条。
