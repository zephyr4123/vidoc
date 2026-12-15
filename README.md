# vidoc

把一个本地 MP4 拆成按秒排好的拼图，帮 Claude Code、Codex 等 AI agent 不靠视频多模态模型也能又快又省、全面地看懂视频。

vidoc 是辅助工具，不限制 AI 怎么看：每张图、每一格都按编号和时间戳回得到原视频，AI 随时可以自己取帧、看高清原图。

## 它产出什么

```text
主图 m0000-p1.jpg：一格一秒（这一秒的最后一帧），一分钟放不下就分几张（p1、p2……）
| 0:00 | 0:01 | ... | 0:05 +3 | ... | 0:14 |
                         |
                         v  +3：这一秒里还有 3 张断点帧
补充图 m0000-s05.jpg：只属于第 5 秒
| 0:05-1 0:05.20 | 0:05-2 0:05.53 | 0:05-3 0:05.87 |
```

拼图只负责让 AI 看懂主线和大致轮廓：每格 200 像素宽，标题、按钮这类大字看得清，竖屏每分钟约 6000 token。要看细节，AI 按编号和时间戳去看原帧。

一秒之内新增的画面信息攒够一个预算，就多留一张断点帧，所以相邻两张留下的帧之间，没被看到的新增信息总小于这个预算。新增信息用 x264 重编码缩略图的字节数来量：滚动、平移几乎不花，新内容才花，闪回旧画面也几乎不花。

## 安装

需要 [uv](https://docs.astral.sh/uv/)。PyAV 自带 FFmpeg，不用另装。

```bash
uv sync
```

## 使用

```bash
# 拆：取材、取帧、拼图
uv run vidoc prepare 视频.mp4 --workdir out/

# 验证：把 AI 看到的格子拼回视频，与原视频三栏并排对比
uv run vidoc replay 视频.mp4 --workdir out/
```

- 产物在 `--workdir`（默认是用户缓存目录下按视频指纹分的目录）：`sheets/` 是拼图，`frames/` 是留下的帧原图，`replay/compare.mp4` 是对比视频，`replay/worst_*.jpg` 是还原最差的时刻。
- `--budget` 调断点预算，默认 3000；越小留的帧越多、越贵。
- 再跑一次时，输入、参数和代码都没变的步骤会跳过。

只接受本地 MP4（至少一路视频流）；网络视频请先自己下载、转成 MP4。

## 开发

```bash
uv run pytest            # 测试（需要系统装有 ffmpeg，用来现场合成测试视频）
uv run ruff check . && uv run ruff format --check .
uv run mypy
uv run lint-imports      # 架构依赖规则
```

## 文档

- [需求](docs/design/requirements.md)：范围、输入、"看全"的粒度
- [架构](docs/design/architecture.md)：流水线、三层归属、取帧规则、实测结果与下一步
