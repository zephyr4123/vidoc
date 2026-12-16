---
name: workflow-timing
description: 会话开启 ultracode 时，讨论、设计和清理盘点这类日常事务仍由主 agent 单独完成，审查阶段才使用 Workflow
metadata:
  type: feedback
---

`AGENTS.md` 已规定多 agent workflow 由用户发起、主体工作由主 agent 亲自完成。补充一点：会话开启 ultracode 不改变这条规则。架构、设计等讨论阶段由用户与主 agent 直接对话推进，起草与修改都由主 agent 完成，不扇出多方案评审、事实核查等子 agent；用户进入审查（审文档、审代码、审方案）时才编排 Workflow。

**Why:** 讨论阶段需要用户与主 agent 紧密往返、逐步对齐，过早扇出会把主导权从讨论双方手中拿走。

清理会话产物（临时文件、测试输出、残留目录）这类事务同理：主 agent 自己盘点、查看后删除，不为盘点编排 Workflow；用户曾明确叫停过这样的 Workflow。

**How to apply:** ultracode 的"每个任务都上 Workflow"在讨论阶段和清理这类日常事务中让位于本条；用户明确要审查时再用。
