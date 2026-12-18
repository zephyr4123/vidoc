<div align="center">

**简体中文** · [English](README.en.md)

<br>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/logo-dark.svg">
  <img src="docs/assets/logo.svg" width="112" alt="vidoc">
</picture>

# vidoc

<h3>Make Video the Agents' Domain, Once Again.</h3>

面向任意 Agent 的视频理解基础设施<br>逐秒拼图 · 原画面取帧 · 声音图表 · 语音转写 · 一视频一目录

[![最新版本](https://img.shields.io/badge/%E6%9C%80%E6%96%B0%E7%89%88%E6%9C%AC-v1.0.0-blue)](https://github.com/zephyr4123/vidoc/releases/latest) ![平台 macOS](https://img.shields.io/badge/%E5%B9%B3%E5%8F%B0-macOS-black?logo=apple) ![Python 3.13 自动安装](https://img.shields.io/badge/Python-3.13%20%C2%B7%20%E8%87%AA%E5%8A%A8%E5%AE%89%E8%A3%85-3776AB?logo=python&logoColor=white) ![接入任意 Agent](https://img.shields.io/badge/%E6%8E%A5%E5%85%A5-%E4%BB%BB%E6%84%8F%20Agent-success) ![无需视频模型](https://img.shields.io/badge/%E8%A7%86%E9%A2%91%E6%A8%A1%E5%9E%8B-%E6%97%A0%E9%9C%80-orange) [![许可证 MIT](https://img.shields.io/badge/%E8%AE%B8%E5%8F%AF%E8%AF%81-MIT-green)](LICENSE)

[定位](#positioning) · [实测](#benchmark) · [快速上手](#quick-start) · [命令](#commands) · [产物](#artifacts) · [原理](#principles) · [开发](#development)

<br>

<img src="docs/assets/hero.zh.png" width="92%" alt="一支 16 秒的视频经 vidoc 处理后，存于同一目录的逐秒拼图、连续帧与声音图表">

<p><sub>示例素材：抖音「权威四分屏淘汰入场卡点模板」（<a href="https://www.douyin.com/video/7714743414205485939">原链接</a>）</sub></p>

</div>

<br>

<h1 id="positioning">🧭 定位</h1>

以 Claude Code 为代表的 Agent 已具备视频理解能力：借助 FFmpeg 抽帧、拼图，逐图识读。症结不在能否理解，而在以下三点：

| 现状 | vidoc |
| :--- | :--- |
| **方向缺失**：无从下手，取样方式因次而异 | **由粗及细**：先逐秒浏览全片，再定位到秒，再取原画面 |
| **均匀取样**：细节与瞬时变化易遗漏，结论多凭推测 | **按变化取样**：逐帧计量新增信息，画面变化处多留帧 |
| **产物分散**：脚本与帧图散落各处，难以复用与清理 | **集中存放**：一视频一目录，便于查看、复用与删除 |

> 编写代码已是 Agent 的本能；vidoc 旨在使视频理解同样成为其本能，安装即用。

### 特性

- **不绑定 Agent**：命令行工具配一份 skill，凡能运行命令、读取图片的 Agent 均可接入，如 Claude Code、Codex、Antigravity；无需视频多模态模型
- **无固定流程**：不预设处理流水线，而是提供一组职责明确的命令，由 Agent 按问题自行选择与组合。长视频先逐秒浏览、再逐段定位；特效片段直接取连续帧；配乐直接读声音图表
- **不限视频类型**：复杂剪辑模板、快节奏剪辑成片、长纪录片、课程录像，以及日常随手拍摄，均以同一组命令处理
- **可回溯**：每张图、每一格均按编号与时间对应原视频，Agent 亦可自行取帧

<br>

<h1 id="benchmark">📊 实测</h1>

同一道题、同一 Agent，装与未装 vidoc 各运行一次。下图为 Claude Code + Opus 5.5 拆解一支 16 秒剪辑模板的全部工具调用：

<p align="center"><img src="docs/assets/trajectory.zh.svg" width="100%" alt="工具调用时间线：未装 vidoc 时自建处理 33 次，装 vidoc 后 6 次，提前 114 秒答完"></p>

<p><sub>自建处理：不经 vidoc 的 Bash 调用，即自行调用 FFmpeg、编写脚本、整理文件</sub></p>

**Claude Code + Opus 5.5 · 两支高难剪辑短片**

| 指标 | 四分屏卡点（0:16） | 蒙版卡点（0:11） |
| :--- | :--- | :--- |
| 用时 | 523 → 409 秒（−22%） | 586 → 362 秒（−38%） |
| 自建处理 | 33 → 6 次 | 31 → 3 次 |
| 缓存读取 token | 2.56M → 1.88M（−27%） | 3.59M → 1.65M（−54%） |
| 工具出错 | 1 → 0 | 1 → 0 |
| 新增文件 | 891 个，散落于运行目录 → 88 个，归于 `~/.vidoc` | 347 个，散落于 `/tmp` → 86 个，归于 `~/.vidoc` |

- **Codex + gpt-6.3-astra**：三道题用时均缩短，分别为 −9%、−23%、−7%
- **完整数据**：四家客户端、三道题，含不占优项，参见[横评报告](docs/benchmark/r1.md)

<br>

<h1 id="quick-start">🚀 快速上手</h1>

**1. 安装**

```bash
git clone https://github.com/zephyr4123/vidoc.git && cd vidoc
sh install.sh
```

新开终端即可使用全局命令 `vidoc`。无需预装 Python 或 uv；程序、依赖、模型、密钥与全部产物均位于 `~/.vidoc/`。

**2. 接入 Agent**

向 Agent（Claude Code、Codex、Antigravity 等）发送：

> 运行 `vidoc skill`，按提示将 vidoc 安装为全局 skill。

**3. 提问**

直接就本地视频或音频提问，例如：

> 详细拆解 `~/Downloads/ref.mp4` 的剪辑手法，剪点与节拍逐一对应。

- **升级**：`vidoc update`，从安装时的源码目录重装
- **卸载**：`vidoc uninstall --yes`，删除整个 `~/.vidoc/`（含密钥），并移除 PATH 与 skill 软链

<br>

<h1 id="commands">🧰 命令</h1>

| 命令 | 用途 | 产物 |
| :--- | :--- | :--- |
| `vidoc info` | 基本信息：时长、画面、编码、音轨、内嵌字幕 | 地图 `README.md` |
| `vidoc browse` | 逐秒浏览：每秒一格，画面变化处另出补充图 | `main/` · `extra/` |
| `vidoc frame` | 取原画面：单帧、连续帧、局部裁切、整片全貌 | `detail/` |
| `vidoc audio` | 声音图表：响度、频段、起音、节拍候选 | `audio/` |
| `vidoc speech` | 转写：本地 whisper 或云端豆包，逐句附起止时间 | `speech/` |
| `vidoc replay` | 验证：将 Agent 所见拼回视频，与原片并排对照 | `replay/` |
| `vidoc list` · `rm` · `clean` | 归档管理：查看、删除单个、全部清空 | — |

<details>
<summary>完整用法</summary>

```bash
vidoc info 视频.mp4
vidoc browse 视频.mp4                              # --budget 调整断点预算，默认 3000，越小留帧越多
vidoc frame 视频.mp4 0:05 0:05-2 0:17.5 0:14..0:16  # 主线格、补充格、精确时刻、连续帧（每张至多 30 帧）
vidoc frame 视频.mp4 0:36..0:39 --crop 0.2,0.37,0.91,0.85
                                                   # 局部裁切：左上、右下按画面比例，裁的是原画面
vidoc audio 视频.mp4 0:44..0:50                     # 整体响度、每分钟声音图与逐秒表，并放大指定区间
vidoc audio 视频.mp4 0:16.4..0:18 --grid 112.81@0:00.401
                                                   # 将选定的节拍候选标回放大的表与图
vidoc audio 配乐.mp3                                # 音频文件：同样的声音图表与节拍候选
vidoc speech 视频.mp4                               # 本地 whisper 离线转写，首次下载约 488 MB 模型
vidoc speech 视频.mp4 1:20..1:45                    # 仅对指定区间单独转写，另存一份，补整片转写漏掉的唱段
vidoc speech 视频.mp4 --engine doubao --language ko # 云端豆包转写并指定语言，音频上传至火山引擎，按时长计费
vidoc replay 视频.mp4
vidoc list
vidoc rm <名字>
vidoc clean --yes
```

- **豆包密钥**：`~/.vidoc/keys/doubao.env`，一行 `VOLC_SPEECH_API_KEY=…`，权限 600；需在豆包语音控制台开通录音文件识别 2.0，火山方舟的 ARK Key 不适用
- **默认引擎与语言**：写入 `~/.vidoc/config.toml` 的 `[speech]`（`engine`、`language`）
- **输入格式**：FFmpeg 可解码的本地视频（MP4、MOV、MKV、WebM、AVI、GIF 等）与音频（MP3、WAV、M4A、FLAC 等）；音频文件仅适用 `info`、`audio`、`speech`；网络视频需先下载

</details>

<br>

<h1 id="artifacts">🗂 产物</h1>

一视频一目录，统一位于 `~/.vidoc/videos/`：

```text
~/.vidoc/videos/<视频名>-<指纹前 8 位>/
├── README.md   地图：原视频、编码与音轨，已有与待生成的产物及耗时
├── main/       主线图：每秒一格（该秒最后一帧），每格标注时间
├── extra/      补充图：该秒内画面再次变化时生成
├── detail/     原画面：vidoc frame 按需提取
├── audio/      声音：对齐时间轴的音轨，每分钟一张声音图与一张逐秒表
├── speech/     转写：逐句一行，附起止时间
└── .state/     内部状态
```

- **一条时间轴**：画面、声音、转写共用同一原点与时间写法；任一产物上的时间可直接传给 `vidoc frame`
- **增量复用**：同一视频按内容识别，改名亦可；重复运行时，输入、参数与代码均未变化的步骤自动跳过
- **读法**：见全局 skill（`~/.vidoc/skill/SKILL.md`），每份地图开头均指向此处

<br>

<h1 id="principles">⚙️ 原理</h1>

<details>
<summary>按变化取样</summary>

- **信息量计量**：每帧缩略图经 x264 重编码，以字节数计新增信息；滚动、平移与闪回旧画面几乎不计，新内容方才计入
- **断点预算**：一秒内新增信息累计达预算即追加一张断点帧，相邻两张保留帧之间未被看到的新增信息始终低于预算
- **分工**：缩略图每格 200 像素宽，承担主线与轮廓，标题、按钮等大字可辨；细节交由 `vidoc frame` 回到原画面
- **用量**：主线图竖屏每分钟约 6100 token，横屏约 2150 token

</details>

<br>

<h1 id="development">🔧 开发</h1>

仓库内以 `uv run vidoc …` 运行当前代码；如需全局命令同步更新，运行 `vidoc update`。

```bash
uv run pytest            # 测试（需系统已装 ffmpeg，用于现场合成测试视频）
uv run ruff check . && uv run ruff format --check .
uv run mypy
uv run lint-imports      # 架构依赖规则
# 真模型转写（默认跳过，门禁中以替身代替）；需先下载模型，以 macOS 的 say 合成人声
VIDOC_TEST_WHISPER_MODEL=~/.vidoc/models/ggml-small.bin uv run pytest tests/split/speech/test_whisper_real.py
```

**发版**：先在 [`CHANGELOG.md`](CHANGELOG.md) 写好新版本一节并提交，再运行 `sh scripts/release.sh X.Y.Z`。脚本核对分支与版本号，改版本号，跑全部门禁，随后提交、打 tag、推送并创建 GitHub Release；任何一步不满足即停下。

<br>

<h1 id="docs">📄 文档</h1>

- [需求](docs/design/requirements.md)：范围、输入、"看全"的粒度
- [架构](docs/design/architecture.md)：产物与模块边界、流水线、取帧规则、实测依据
- [横评设计](docs/benchmark/design.md)：测法、口径与决策
- [横评第一轮](docs/benchmark/r1.md)：四家客户端、三道题的完整数据
- [更新日志](CHANGELOG.md) · [许可证 MIT](LICENSE)
