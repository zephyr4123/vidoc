---
name: dogfood-production-install
description: 功能验证与实测一律用本机全局安装的 vidoc 命令，以真实用户身份进行
metadata:
  node_type: memory
  type: feedback
  originSessionId: a40a9a17-c39f-4327-93fb-a638209ecc9c
  modified: 2026-12-15T13:05:58.916Z
---

本机已通过 `sh install.sh` 全局安装 vidoc（程序与产物均在 `~/.vidoc/`）。此后的测试与实测均在这套生产环境中进行，并以真实用户的身份使用。

- 跑视频、看产物、验证新功能：使用全局命令 `vidoc …`，产物从 `~/.vidoc/videos/` 读取；不再使用 `uv run vidoc --workdir` 或仓库内的 `out/`。
- 改完代码后先执行 `vidoc update`，再以用户身份验证；`uv run pytest` 等开发门禁照常在仓库内运行。
- 以用户视角留意体验问题（提示语、报错、路径、耗时），发现即报告。

**Why:** 项目以 CLI 为第一性原理，程序与产物统一收纳于 `~/.vidoc/`（架构决策 9、11）；只有在真实安装上使用，才能暴露安装、升级、路径与提示等仅在生产环境出现的问题。

**How to apply:** 涉及“跑一下看看”“实测”“验证效果”的任务，先确认全局 `vidoc` 为最新（必要时 `vidoc update`），再用它完成；汇报时给出 `~/.vidoc/videos/` 下的产物路径。
