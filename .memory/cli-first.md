---
name: cli-first
description: CLI 为第一原则，使用与开发均以 Agent 为第一使用者；固定的开发、调试、发版操作收进 vidoc dev，不写独立脚本
metadata:
  node_type: memory
  type: feedback
  originSessionId: 96eed699-5247-46ff-a0b0-750bd478f529
  modified: 2026-12-18T14:38:59.340Z
---

vidoc 的设计理念（2026-12-18 定）：CLI 为第一原则，使用与开发均以 Agent 为第一使用者。

- 全部能力以命令提供，人与 Agent 共用同一套命令；命令不交互，输出给出产物位置与下一步，出错时退出码非零并写明原因。
- 会反复执行的开发、调试、发版操作（门禁检查、真模型测试、发版等）收进 `vidoc dev` 子命令，不写 `scripts/` 下的独立脚本，也不在文档里让人手敲长命令。
- 新增此类固定操作时，加为 `vidoc dev` 的子命令或选项，并配测试。

**Why:** 用户认为 CLI 的重要性在于统一收纳、统一处理；脚本与手敲命令分散且不可发现，Agent 也难以直接调用。

**How to apply:** 出现第二次手动执行的开发操作，即考虑收进 `vidoc dev`。README 的「设计理念」一节对外表述同一原则，见 [[readme-style]]。
