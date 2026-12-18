<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/logo-dark.svg">
    <img src="docs/assets/logo.svg" alt="vidoc" width="240">
  </picture>
</p>

# vidoc

给 Claude Code、Codex 等 AI agent 一组看本地视频和音频的命令，不靠视频多模态模型：基本信息、取原画面、按秒排好的拼图、声音图表、转写，按问题组合；每一格都标着时间，看不清的能回到原画面。速度、成本、准确度上的效果，以后用公平的 benchmark 测过再说。

vidoc 是辅助工具，不限制 AI 怎么看：每张图、每一格都按编号和时间戳回得到原视频，用 `vidoc frame` 或 AI 自己的工具都能取原画面。

## 为什么做

在借助 AI 编写代码制作视频的过程中，我会向它提供参考视频。AI 看似能够理解这些视频，但处理方式缺乏统一章法：每次都临时组合 ffmpeg 等工具进行抽帧、裁剪与拼图，做法因次而异，结果也无法复用。

vidoc 的目标是为这一环节提供统一的工具与产物：画面按秒组织，每格标注时间，细节可回溯至原始画面，所有结果收在同一处，使 AI 对参考视频的理解清晰、可核对。本项目首先服务于我自身的创作需求。

## 它产出什么

一个视频一个目录，都在 `~/.vidoc/videos/` 下：

```text
~/.vidoc/videos/<视频名>-<指纹前 8 位>/
|-- README.md          地图：这个目录的目录，只写这个视频的事实：原视频在哪、编码和音轨，已有什么、在哪，还没有什么、要多久
|-- main/              主线图：vidoc browse 生成，一格一秒（这一秒的最后一帧），一分钟放不下分几张
|   `-- m0000-p1.jpg   | 0:00 | 0:01 | ... | 0:05 +3 | ... | 0:14 |
|-- extra/             补充图：一秒一张，只有这一秒里画面又变过才有
|   `-- m0000/s05.jpg  | 0:05-1 0:05.20 | 0:05-2 0:05.53 | 0:05-3 0:05.87 |
|-- detail/            细节：vidoc frame 按需取的原画面，取了才有
|-- audio/             声音：vidoc audio 生成：对齐时间轴的音轨，每分钟一张声音图和一张逐秒表（含起音和节拍候选）
|-- speech/            转写：vidoc speech 生成，一次转写一份全文，一句一行带起止
`-- .state/            程序自用，AI 不用看
```

每条命令回答一类问题，彼此没有先后依赖，AI 按问题组合；读法写在全局一份的 skill 里（`~/.vidoc/skill/SKILL.md`），地图开头指过去。`vidoc frame` 取原画面：某一刻的原尺寸单帧，一段时间的连续帧，整片均匀 30 格的全貌图；`vidoc browse` 把整片拆成主线图和补充图；`vidoc audio` 画声音图表；`vidoc speech` 转写。画面、声音、转写共用一条时间轴，任何产物上打印的时间原样写进 `vidoc frame` 就是那一刻的画面。第一次碰一个视频时，命令输出的最后写着已有的、还没有的、各要多久和地图的路径。

缩略图只负责主线和大致轮廓：每格 200 像素宽，标题、按钮这类大字看得清，竖屏每分钟约 6000 token。

一秒之内新增的画面信息攒够一个预算，就多留一张断点帧，所以相邻两张留下的帧之间，没被看到的新增信息总小于这个预算。新增信息用 x264 重编码缩略图的字节数来量：滚动、平移几乎不花，新内容才花，闪回旧画面也几乎不花。

## 安装

在源码目录里运行一次：

```bash
sh install.sh
```

新开一个终端就有全局命令 `vidoc`，之后所有操作都只用它。不需要先装别的：机器上没有 uv 会自动下载，Python 也由它下载，不用系统的。程序、依赖、模型、密钥和全部产物都在 `~/.vidoc/` 这一个目录里。

```bash
vidoc update               # 升级：从安装时的源码目录重装
vidoc uninstall --yes      # 卸载：删掉整个 ~/.vidoc/（连同密钥），去掉 shell 配置里加的 PATH 和 skill 软链
```

想让 AI agent（Claude Code、Codex、Antigravity 等）遇到视频就自动想到用 vidoc，对它说：**运行命令 `vidoc skill`，按它的提示把 vidoc 装成你的全局 skill。** 它会判断自己的 skill 目录在哪，运行 `vidoc skill <目录>` 建一个软链；vidoc 记下这个软链，卸载时一并删掉。

## 使用

```bash
vidoc info 视频.mp4        # 基本信息：时长、画面、编码、音轨、字幕
vidoc browse 视频.mp4      # 逐秒浏览：主线图、补充图，地图最后多一张逐秒表
vidoc frame 视频.mp4 0:05 0:05-2 0:17.5 0:14..0:16
                           # 取原画面：主线格、补充格、精确时间、一段时间的连续帧（最多 30 帧拼一张）
vidoc frame 视频.mp4 0:36..0:39 --crop 0.2,0.37,0.91,0.85
                           # 只取画面的一块：左上、右下按画面比例写，裁的是原画面
vidoc audio 视频.mp4 0:44..0:50
                           # 看声音：整体响度，每分钟一张声音图和逐秒表，放大 0:44..0:50 这一段
vidoc speech 视频.mp4
                           # 转写整片（不写 --engine 是 whisper，本机离线，第一次下载约 488 MB 的模型），之后声音图表叠着它；
                           # 写了时间段就只把那几段各自单独转写一遍（整片可能漏掉的唱段），另存一份
vidoc speech 视频.mp4 --engine doubao --language ko
                           # 用云端的豆包语音转写、按韩语听：音频传到火山引擎，按时长计费；
                           # 密钥放在 ~/.vidoc/keys/doubao.env（一行 VOLC_SPEECH_API_KEY=…，权限 600）；
                           # 不写 --engine、--language 时用的引擎和语言，可以写进 ~/.vidoc/config.toml 的 [speech]（engine、language）；
                           # Key 在豆包语音控制台新建、开通录音文件识别 2.0（火山方舟的 ARK Key 用不了）
vidoc audio 视频.mp4 0:16.4..0:18 --grid 112.81@0:00.401
                           # 把选定的节拍候选标回放大的表和图上：表里一列"拍"，图上画拍线
vidoc audio 配乐.mp3       # 音频文件也行：同样的声音图表和节拍候选，没有画面
vidoc replay 视频.mp4      # 验证：把 AI 看到的格子拼回视频，与原视频三栏并排对比
vidoc list                 # 处理过哪些视频、各占多少、地图在哪
vidoc rm <名字>            # 删掉一个视频的产物（名字见 vidoc list），原视频不动
vidoc clean --yes          # 删掉全部视频的产物
```

- 地图在视频目录里（`~/.vidoc/videos/<名字>/README.md`），第一次对一个视频跑命令时、`vidoc info`、`vidoc browse`、`vidoc list` 都打印它的路径；没装 skill 的 agent 也能顺着地图开头那一行找到读法。
- `--budget` 调断点预算，默认 3000；越小留的帧越多、越贵。
- 同一个视频（按内容认，改名也认得）再跑一次时，输入、参数和代码都没变的步骤会跳过；同样的取帧、放大、转写请求直接返回存下的那份。

接受本地视频文件，FFmpeg 能解出画面就行：MP4、MOV、MKV、WebM、AVI、GIF 等，不用转格式。音频文件（MP3、WAV、M4A、FLAC 等）没有画面，`info`、`audio`、`speech` 照常用。网络视频要先下载到本地。

## 开发

仓库里用 `uv run vidoc …` 跑当前代码；改完想让全局命令也用上，运行 `vidoc update`。

```bash
uv run pytest            # 测试（需要系统装有 ffmpeg，用来现场合成测试视频）
uv run ruff check . && uv run ruff format --check .
uv run mypy
uv run lint-imports      # 架构依赖规则
# 真模型转写（默认跳过：门禁里转写用替身）；要先下过模型，用 macOS 的 say 合成人声
VIDOC_TEST_WHISPER_MODEL=~/.vidoc/models/ggml-small.bin uv run pytest tests/split/speech/test_whisper_real.py
```

## 文档

- [需求](docs/design/requirements.md)：范围、输入、"看全"的粒度
- [架构](docs/design/architecture.md)：产物与模块边界、流水线、三层归属、取帧规则、实测依据与下一步
- [横评](docs/benchmark/design.md)：vidoc 的效果怎么测，设计与决策（讨论中）
