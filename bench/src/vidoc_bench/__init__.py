"""vidoc 横评：同一个客户端和模型，装与不装 vidoc，看同一支视频、答同一个问题。

- env/      环境层，四家共用：一次运行的目录、PATH 里的工具、装不装 vidoc（组）、运行前后的文件
- clients/  适配器，每家一个：接登录、装 skill、怎么启动、怎么读会话记录
- runner    跑一次：环境层搭好 → 适配器启动 → 收会话记录 → 归档
设计与决策见 docs/benchmark/design.md。
"""
