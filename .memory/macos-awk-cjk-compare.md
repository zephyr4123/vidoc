---
name: macos-awk-cjk-compare
description: macOS 自带 awk 在 UTF-8 中文环境下用 == 比较中文字符串会误判相等，筛选标记改用 ASCII 或 Python
metadata:
  node_type: memory
  type: feedback
  originSessionId: a40a9a17-c39f-4327-93fb-a638209ecc9c
  modified: 2026-12-16T13:52:35.671Z
---

macOS 自带的 awk（version 20200816）按当前 locale 的排序规则比较字符串。在 `en_US.UTF-8` 下，两个不同的中文字符串用 `==` 比较结果为真，例如 `"可删" == "最近在用"`；设 `LC_ALL=C` 后结果才正确。用作数组键时按字节区分，不受影响。

**Why:** 2026-12-16 清理磁盘时，用 awk 按中文标记"可删/最近在用"筛选要删除的目录，结果本该保留的一个目录也被删了（只是可再生的编译缓存，未造成数据损失）。

**How to apply:** 决定删除、移动等不可逆操作的筛选条件不要用中文字符串比较；标记用 ASCII（如 `keep`/`drop`），或改用 Python 筛选；必须用 awk 时加 `LC_ALL=C`。删除前先打印最终清单核对一遍。
