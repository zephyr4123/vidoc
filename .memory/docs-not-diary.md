---
name: docs-not-diary
description: 设计文档只写现在的设计、理由和支撑它的实测，不记每一轮怎么改过来的；过程留在 git log
metadata:
  node_type: memory
  type: feedback
  originSessionId: 96eed699-5247-46ff-a0b0-750bd478f529
  modified: 2026-12-18T01:30:37.621Z
---

设计文档（`docs/design/architecture.md` 等）只写现在是什么、为什么、凭什么实测，不写"第几轮发现、原来怎样、审查后改成"这类过程。

**Why:** 2026-12-17 用户要求清理架构文档，"别当日记本"：当时 8.4 万字里一半以上是试用和审查的经过，读的人要自己拼出现状；过程在 git log 和提交说明里都有。

**How to apply:**
- 改设计时直接改对应小节的现状描述，理由和实测数字写在它旁边；不在"下一步"里追加"已做"的条目。
- "下一步"一节只列还没做的事和已知未处理的观察。
- 过程、改前改后的对照写进提交说明。
- 只作背景、不能当结论的对照观测，放到它服务的文档里（横评的放 `docs/benchmark/design.md`）。

与 [[objective-presentation]] 的写法一致。
