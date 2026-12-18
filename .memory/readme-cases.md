---
name: readme-cases
description: README「案例」一节是持续补充的案例集，展示精确解读后的组合用法；成片经 kineto asset add 托管在 kineto 现有的 COS 桶，README 用封面图链接
metadata:
  node_type: memory
  type: project
  originSessionId: 96eed699-5247-46ff-a0b0-750bd478f529
  modified: 2026-12-18T15:16:40.688Z
---

README 的「🎬 案例」一节（2026-12-18 建，位于「定位」与「实测」之间）是案例集，用于说明 vidoc 提高上限：视频经精确解读后，学习手法、复刻成片均可顺势展开。第一个案例为《冰与熔》；用户会陆续补充新的复刻案例。

- **视频提示词逆向**：用户定的另一层定位。AI 视频佳作常被追问提示词；Agent 借 vidoc 逐镜读出主体、景别、运镜、光色与节奏，整理为提示词交给视频模型复现。README 案例一节开头点明这一用途，案例步骤里的「生成」写作依解读逆向出分镜与提示词。主语是借助 vidoc 的 Agent：提示词由 Agent 写，vidoc 提供读法与取材。

- **写法**：每个案例写明是示例，列出组合方式的步骤（解读 → 生成 → 剪辑等），只作展示，不写成本与耗时。
- **成片托管**：在 kineto 项目里用 `./kineto asset add` 上传到其现有 COS 桶并登记（不建新桶），README 链接 kineto 配置里 `publicUrl` 下的地址；许可一栏如实写明画面与配乐的来源。kineto 的登记表变更单独开分支提交，不混入其他视频分支。
- **封面**：GitHub README 不能播放外部视频，以封面图链接成片。封面由 `vidoc frame` 取四个代表性时刻的原画面，拼成 2×2 并加播放按钮，放在 `docs/assets/cases/`。
- **署名**：参考片与配乐注明原链接，见 [[readme-style]]。

**Why:** 用户认为精确理解视频的价值不止于效率，更在于能衔接生成、剪辑做出新作品；案例集是这一点的展示位。

**How to apply:** 新增案例时沿用上述托管、封面与写法；做法细节写进 `skill/` 对应页面，README 只链接。
