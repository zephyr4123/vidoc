---
name: clean-means-concentrated
description: "干净"指产物集中在一处、便于增删查改，不只是产物少；用户视之为 vidoc 的主要特点
metadata:
  type: user
---

用户所说的"干净"有两层：产物少，以及产物集中在同一处、按视频归档，便于查找、删除和清理（增删查改）。用户认为后一层是 vidoc 相对 agent 自行处理视频的主要特点之一。

- 不装 vidoc 时，各家 agent 的中间产物位置各不相同：工作目录上一级、`/tmp`、客户端自己的暂存区、HOME、视频旁边，均无清单。
- 第一轮横评（2026-12-17）中，Claude、agy 装 vidoc 后 95%–100% 的产物落在 vidoc 目录；Codex 仍大量写 `/tmp`；带硬字幕的长片上 Claude 另写了文字识别，产物又散到 vidoc 目录之外。

**How to apply:** 量"干净"时同时统计落点个数和 vidoc 目录所占比例，不只看总量；写 README 或做设计时，把"集中、可管理"作为独立的卖点对待，与"少"分开陈述。相关：[[everything-in-vidoc-home]]、[[claims-need-benchmark]]。
