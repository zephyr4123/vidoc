---
name: pragmatic-isolation
description: 搭评测、测试这类环境时，先在本机跑、复用已有登录，容器只作参考；够用即可，不为干净走极端
metadata:
  node_type: memory
  type: feedback
  originSessionId: 96eed699-5247-46ff-a0b0-750bd478f529
  modified: 2026-12-18T02:00:21.634Z
---

搭横评环境这类基础设施时，默认在本机跑、复用各客户端已有的登录。容器这类重隔离只作参考，不当成必须做到的标准。干净程度够用就行：挡掉会影响结果的东西（全局 skill、全局指令、记忆），其余不追求。

**Why:** 2026-12-17 探查横评环境层时，用户叫停了刚开始的 docker 镜像构建，原话是"别死磕 docker，这只是一种参考，实在不行就在本机跑，复用本机的各种登录状态，别为了干净而极端了"。横评的定位是适当验证，不是科研（见 `docs/benchmark/design.md`）。

**How to apply:**
- 先确认本机方案（每次运行一个目录、临时 HOME、按客户端接登录）能不能满足要求，再考虑容器、重新登录这类重方案。
- 要动重基础设施前先说明理由并问一句，不直接开始构建。
- 隔离只针对会让结果不公平的东西，并写明挡掉了什么、留下了什么。

相关：[[claims-need-benchmark]]、[[keep-features-light]]
