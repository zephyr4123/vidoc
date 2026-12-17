---
name: everything-in-vidoc-home
description: 依赖与下载统一收纳：开发依赖只进项目 .venv（uv add），运行时的依赖、模型、缓存与云端密钥只进 ~/.vidoc/，第三方库的默认下载目录要显式改掉
metadata:
  type: feedback
---

装包、下载一律进统一的环境，不得散落在机器各处：

- 开发依赖用 `uv add` 装进项目自己的 `.venv`，同时写入 `pyproject.toml` 与 `uv.lock`；不用全局 pip，不装进全局 Python。
- 运行时的东西（vidoc 的依赖、Whisper 等模型、缓存）只放在 `~/.vidoc/` 下，例如模型放 `~/.vidoc/models/`。
- 例外：用户的原视频不收进 `~/.vidoc/`，既不移动也不复制。vidoc 只读原视频、按内容指纹认它，产物是能从原视频重新生成的缓存。2026-12-15 讨论后决定，理由：移动会改动用户的文件，且 `vidoc rm`、`vidoc clean` 会删掉唯一的一份；复制使占用翻倍，用户删除原视频后副本仍留在隐藏目录里。视频挪位后的接续，由每条命令以本次给出的路径为准来解决，不靠收纳原视频。
- 云端服务的密钥也只放在 `~/.vidoc/keys/<引擎>.env`，权限 600：不读环境变量，不散在 `~/.config` 等处，不经命令行参数写入（`ps` 全机可见），不进日志和错误信息；`vidoc rm`、`vidoc clean` 只清 `videos/`，不能删到它，卸载时一并删除。2026-12-16 接入豆包语音转写时由用户定。
- 第三方库常有自己的默认下载或缓存位置（如 pywhispercpp 按 platformdirs 放进系统的应用数据目录，Hugging Face 放进 `~/.cache/huggingface`），接入时要显式改到 `~/.vidoc/` 下，并用测试确认不往别处写。

**Why:** 用户把"单一数据源、统一收纳"定为 vidoc 的原则，整个产品是一个小沙箱：查、删、卸载都只需面对 `~/.vidoc/` 一个目录。散落的依赖和模型会在卸载后留下垃圾。

**How to apply:** 每引入一个会下载或缓存文件的依赖，先查清它默认写到哪里，再改到 `~/.vidoc/` 下。与 [[dogfood-production-install]] 配合：实测用全局安装，它的全部内容都在 `~/.vidoc/` 里。
