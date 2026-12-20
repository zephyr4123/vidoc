<div align="center">

**简体中文** · [English](README.en.md)

<br>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/logo-dark.svg">
  <img src="docs/assets/logo.svg" width="112" alt="vidoc">
</picture>

# vidoc

<h3>Make Video the Agents' Domain, Once Again.</h3>

Agent 视频精读<br>逐秒拼图 · 原画面取帧 · 声音图表 · 语音转写 · 一视频一目录

<br>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/agents-dark.svg">
  <img src="docs/assets/agents.svg" width="464" alt="适用于 Claude Code、Codex、Antigravity、Pi">
</picture>

<sub>适用于任意可运行命令、读取图片的 Agent</sub>

<br>

[![最新版本](https://img.shields.io/badge/%E6%9C%80%E6%96%B0%E7%89%88%E6%9C%AC-v1.1.1-blue)](https://github.com/zephyr4123/vidoc/releases/latest) ![平台 macOS](https://img.shields.io/badge/%E5%B9%B3%E5%8F%B0-macOS-black?logo=apple) ![Python 3.13 自动安装](https://img.shields.io/badge/Python-3.13%20%C2%B7%20%E8%87%AA%E5%8A%A8%E5%AE%89%E8%A3%85-3776AB?logo=python&logoColor=white) ![接入任意 Agent](https://img.shields.io/badge/%E6%8E%A5%E5%85%A5-%E4%BB%BB%E6%84%8F%20Agent-success) ![无需视频模型](https://img.shields.io/badge/%E8%A7%86%E9%A2%91%E6%A8%A1%E5%9E%8B-%E6%97%A0%E9%9C%80-orange) [![许可证 MIT](https://img.shields.io/badge/%E8%AE%B8%E5%8F%AF%E8%AF%81-MIT-green)](LICENSE)

[定位](#positioning) · [案例](#cases) · [实测](#benchmark) · [快速上手](#quick-start) · [命令](#commands) · [产物](#artifacts) · [原理](#principles) · [开发](#development)

<br>

<a href="https://kineto.zephyrxiang.com/renders/vidoc-promo/vidoc-promo-875c0c4b0200.mp4"><img src="docs/assets/film.webp" width="92%" alt="宣传片预览：五张帧聚成 vidoc 标志，全片铺成时间轴，画面碎成提示词又长成新画面，四支案例左右对照；点击观看完整宣传片"></a>

<p><sub>▶ <a href="https://kineto.zephyrxiang.com/renders/vidoc-promo/vidoc-promo-875c0c4b0200.mp4"><b>完整宣传片</b></a> · 2 分 04 秒 · 有声<br><a href="https://kineto.zephyrxiang.com/renders/vidoc-promo/vidoc-promo-875c0c4b0200.mp4#t=23.6">0:24 逐秒浏览</a> · <a href="https://kineto.zephyrxiang.com/renders/vidoc-promo/vidoc-promo-875c0c4b0200.mp4#t=31.5">0:31 原画面取帧</a> · <a href="https://kineto.zephyrxiang.com/renders/vidoc-promo/vidoc-promo-875c0c4b0200.mp4#t=39.3">0:39 声音图表</a> · <a href="https://kineto.zephyrxiang.com/renders/vidoc-promo/vidoc-promo-875c0c4b0200.mp4#t=44.5">0:44 语音转写</a> · <a href="https://kineto.zephyrxiang.com/renders/vidoc-promo/vidoc-promo-875c0c4b0200.mp4#t=61">1:01 提示词逆向</a> · <a href="https://kineto.zephyrxiang.com/renders/vidoc-promo/vidoc-promo-875c0c4b0200.mp4#t=70.8">1:11 案例对照</a></sub></p>

</div>

<br>

<h1 id="positioning">🧭 定位</h1>

Agent 已能理解视频：抽帧、拼图、逐图识读。症结在于以下三点：

| 现状 | vidoc |
| :--- | :--- |
| **方向缺失**：无从下手，取样因次而异 | **由粗及细**：逐秒浏览 → 定位到秒 → 取原画面 |
| **均匀取样**：瞬时变化易遗漏，结论多凭推测 | **按变化取样**：逐帧计量新增信息，变化处多留帧 |
| **产物分散**：脚本与帧图散落各处 | **集中存放**：一视频一目录，便于查看、复用、删除 |

> 编写代码已是 Agent 的本能；vidoc 旨在使视频理解同样成为其本能，安装即用。

### 设计理念

**CLI 为第一原则**：使用与开发，均以 Agent 为第一使用者。

- **命令即接口**：全部能力以命令提供，人与 Agent 共用同一套
- **无交互**：不弹窗，不等待输入；批量删除须显式 `--yes`
- **输出即指引**：每次运行给出产物位置与下一步；出错时退出码非零，原因写明
- **开发亦然**：测试、门禁、发版同为命令（`vidoc dev`），不另设脚本

### 特性

| 不绑定 Agent | 无固定流程 | 不限视频类型 | 可回溯 |
| :--- | :--- | :--- | :--- |
| 命令行工具 + skill<br>能运行命令、读取图片<br>无需视频多模态模型 | 一组职责明确的命令<br>由 Agent 按需组合<br>长片、特效、配乐各有其法 | 复杂剪辑模板<br>快节奏剪辑成片<br>长纪录片、课程录像<br>日常随手拍摄 | 每格均标编号与时间<br>任一时间回取原画面 |

<br>

<h1 id="cases">🎬 案例</h1>

**提高上限**：视频一经精确解读，学习手法、复刻成片均可顺势展开。

**视频提示词逆向**：AI 视频佳作之下，常有人追问提示词。<br>Agent 借助 vidoc 逐镜读出主体、景别、运镜、光色与节奏，整理为提示词，交由视频模型复现。

以下案例仅为示例，展示组合方式；持续补充。<br>左为原片，右为成片，同步播放。

### 紫禁城 · 国风 2D 动作动画

<a href="https://kineto.zephyrxiang.com/assets/96/96ad405bd7cd33be4eec810d2b5e1eb1d1b8de47e396433825fddcb51d668a66.mp4"><img src="docs/assets/cases/zijincheng-2d-action.jpg" width="100%" alt="左为抖音原片，右为复刻成片，取两个相同时刻对照；点击观看左右对照"></a>

<p align="center"><sub>45 秒 · 1080p · 11 个镜头 · 4 处冲击帧 · 2D 手绘赛璐璐动作复刻 · <a href="https://kineto.zephyrxiang.com/assets/96/96ad405bd7cd33be4eec810d2b5e1eb1d1b8de47e396433825fddcb51d668a66.mp4">观看对照</a></sub></p>

| 步骤 | 做法 |
| :--- | :--- |
| **1. 解读** | vidoc 逐镜拆解 11 镜运镜、4 处冲击帧、折返轨迹与布料动态，核对原声循环点 |
| **2. 生成** | 逆向出像素级主提示词，以可灵 4.5 Preview 生成 45 秒底片并局部补拍 2 处细节 |
| **3. 剪辑** | 以 FFmpeg 按 24 fps 逐段变速对齐全部切点，混入原声与原生音效，vidoc 逐帧验收 |

- **原片**：抖音 @一方禁行X「可灵 4.5 Preview 测试第二弹」2D 动作动画（[原链接](https://www.douyin.com/video/7719430738085334649)）；配乐为原片所用的抖音 @相思.《Meiyo to Songen（氛围版）》
- **工具**：vidoc 解读与验收 · 可灵 4.5 Preview 生成 · Python 与 FFmpeg 精剪、混音

### 战地 1 · 最后攻势

<a href="https://kineto.zephyrxiang.com/assets/da/daeb6c0a7a32f3d4c1f776a0b18695ca8890a36aa4df7bcbf402653095370e79.mp4"><img src="docs/assets/cases/zhandi1-zuihou-gongshi.jpg" width="100%" alt="左为抖音原片，右为复刻成片，取两个相同时刻对照；点击观看左右对照"></a>

<p align="center"><sub>55 秒 · 1080p · 5 段 · 7 条生成素材 · 分屏、斜劈与竖条转场 · <a href="https://kineto.zephyrxiang.com/assets/da/daeb6c0a7a32f3d4c1f776a0b18695ca8890a36aa4df7bcbf402653095370e79.mp4">观看对照</a></sub></p>

| 步骤 | 做法 |
| :--- | :--- |
| **1. 解读** | vidoc 逐帧拆解剪点、遮幅与分格调色，于全曲中定位配乐，分离出人声 |
| **2. 生成** | 依解读逆向出分段提示词，以可灵 4.5 Preview 生成 7 条素材 |
| **3. 剪辑** | 以代码复刻版式、转场、字幕与标签，混入原片人声，vidoc 逐帧验收 |

- **原片**：抖音 @超级无敌权限大王《战地 1》「最后攻势」混剪（[原链接](https://www.douyin.com/video/7556458359013018931)）；配乐为原片所用的《The King》，人声取自原片
- **工具**：vidoc 解读与验收 · 可灵 4.5 Preview 生成 · Python 与 FFmpeg 合成画面、混音

### 大远征 · 蒙版卡点

<a href="https://kineto.zephyrxiang.com/assets/be/be6b9513abae555a15d78fdf466560c4f04a4b9e2e095eca360ae4ce5f994b3f.mp4"><img src="docs/assets/cases/dayuanzheng-mask.jpg" width="100%" alt="左为抖音原片，右为复刻成片，取两个相同时刻对照；点击观看左右对照"></a>

<p align="center"><sub>11 秒 · 1080p · 15 幅画 · 4 种蒙版拼法 · <a href="https://kineto.zephyrxiang.com/assets/be/be6b9513abae555a15d78fdf466560c4f04a4b9e2e095eca360ae4ce5f994b3f.mp4">观看对照</a></sub></p>

| 步骤 | 做法 |
| :--- | :--- |
| **1. 解读** | vidoc 逐帧拆解：180 BPM、八拍一循环，卡片与拼块落在拍与半拍 |
| **2. 生成** | 逆向出一条像素级提示词，以可灵 4.5 Preview 一次生成全片 |
| **3. 剪辑** | 以代码按原片剪点逐段变速，配原声，vidoc 逐帧验收 |

- **原片**：抖音 @大贤者贝利萨留考尔「大远征」蒙版卡点（[原链接](https://www.douyin.com/video/7715859739917558961)）；配乐为原片原声
- **工具**：vidoc 解读与验收 · 可灵 4.5 Preview 生成 · FFmpeg 按拍对齐

### 冰与熔

<a href="https://kineto.zephyrxiang.com/assets/6d/6dc30f12bb2fd0cf9295b0b2c060731d353dc9558ec9bc593b268895797cb646.mp4"><img src="docs/assets/cases/bing-yu-rong.jpg" width="100%" alt="左为抖音参考片，右为新作《冰与熔》，取两个相同时刻对照；点击观看左右对照"></a>

<p align="center"><sub>21 秒 · 1080p · 44 个镜头 · 写实科幻混剪 · <a href="https://kineto.zephyrxiang.com/assets/6d/6dc30f12bb2fd0cf9295b0b2c060731d353dc9558ec9bc593b268895797cb646.mp4">观看对照</a></sub></p>

| 步骤 | 做法 |
| :--- | :--- |
| **1. 解读** | vidoc 拆解抖音参考片：两段式结构、闪切节奏、低音后一拍一刀、冷暖交替 |
| **2. 生成** | 依解读结果逆向出分镜与提示词，以可灵 4.5 Preview 一次生成全片 |
| **3. 剪辑** | 以代码按拍微调每个镜头，vidoc 逐镜验收 |

- **参考片**：抖音 @一帧宇宙 科幻混剪（[原链接](https://www.douyin.com/video/7641961008700919066)）；仅借鉴手法，内容为新作；配乐为参考片原声
- **工具**：vidoc 解读与验收 · 可灵 4.5 Preview 生成 · kineto（Remotion）剪辑

<sub>左侧原片版权归原作者，仅作对照展示并注明出处；权利人如需移除，请提交 issue。<br>做法详见 [`skill/remake.md`](skill/remake.md)。</sub>

<br>

<h1 id="benchmark">📊 实测</h1>

同一道题、同一 Agent，装与未装 vidoc 各运行一次。

<p align="center"><img src="docs/assets/trajectory.zh.svg" width="100%" alt="工具调用时间线：未装 vidoc 时自建处理 33 次，装 vidoc 后 6 次，提前 114 秒答完"></p>

<p><sub>Claude Code + Opus 5.5 拆解一支 16 秒剪辑模板的全部工具调用<br>自建处理：不经 vidoc 的 Bash 调用，即自行调用 FFmpeg、编写脚本、整理文件</sub></p>

**Claude Code + Opus 5.5 · 两支高难剪辑短片**

| 指标 | 四分屏卡点（0:16） | 蒙版卡点（0:11） |
| :--- | :--- | :--- |
| 用时 | 523 → 409 秒（−22%） | 586 → 362 秒（−38%） |
| 自建处理 | 33 → 6 次 | 31 → 3 次 |
| 缓存读取 token | 2.56M → 1.88M（−27%） | 3.59M → 1.65M（−54%） |
| 工具出错 | 1 → 0 | 1 → 0 |
| 新增文件 | 891 个，散落于运行目录 → 88 个，归于 `~/.vidoc` | 347 个，散落于 `/tmp` → 86 个，归于 `~/.vidoc` |

- **Codex + gpt-6.3-astra**：三道题用时均缩短（−9%、−23%、−7%）
- **完整数据**：四家客户端、三道题，含不占优项，见[横评报告](docs/benchmark/r1.md)

<br>

<h1 id="quick-start">🚀 快速上手</h1>

**1. 安装**

```bash
git clone https://github.com/zephyr4123/vidoc.git && cd vidoc
sh install.sh
```

- 新开终端即可使用 `vidoc`
- 无需预装 Python 或 uv
- 程序、依赖、模型、密钥与产物均位于 `~/.vidoc/`

**2. 接入 Agent**

向所用的 Agent 发送：

> 运行 `vidoc skill`，按提示将 vidoc 安装为全局 skill。

**3. 提问**

直接就本地视频或音频提问，例如：

> 详细拆解 `~/Downloads/ref.mp4` 的剪辑手法，剪点与节拍逐一对应。

- **升级**：`vidoc update`
- **卸载**：`vidoc uninstall --yes`，删除 `~/.vidoc/`（含密钥）及 PATH、skill 软链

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
vidoc rm 视频.mp4                                   # 删除该视频的产物；也可写 vidoc list 中的名字
vidoc clean --yes
```

- **豆包密钥**：`~/.vidoc/keys/doubao.env`，一行 `VOLC_SPEECH_API_KEY=…`，权限 600
- **豆包服务**：豆包语音控制台开通「录音文件识别 2.0」；火山方舟的 ARK Key 不适用
- **默认引擎与语言**：`~/.vidoc/config.toml` 的 `[speech]`（`engine`、`language`）
- **视频格式**：FFmpeg 可解码的本地视频，如 MP4、MOV、MKV、WebM、AVI、GIF
- **音频格式**：MP3、WAV、M4A、FLAC 等，适用 `info`、`audio`、`speech`
- **网络视频**：需先下载

</details>

<br>

<h1 id="artifacts">🗂 产物</h1>

<div align="center">

<img src="docs/assets/hero.zh.png" width="92%" alt="一支 16 秒的视频经 vidoc 处理后，存于同一目录的逐秒拼图、连续帧与声音图表">

<p><sub>示例素材：抖音「权威四分屏淘汰入场卡点模板」（<a href="https://www.douyin.com/video/7714743414205485939">原链接</a>）</sub></p>

</div>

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

- **一条时间轴**：画面、声音、转写共用原点与时间写法；任一时间可直接传给 `vidoc frame`
- **增量复用**：按内容识别视频，改名不影响；输入、参数、代码未变的步骤自动跳过
- **读法**：全局 skill（`~/.vidoc/skill/SKILL.md`），每份地图开头均有指引

<br>

<h1 id="principles">⚙️ 原理</h1>

<details>
<summary>按变化取样</summary>

- **信息量计量**：缩略图经 x264 重编码，以字节数计新增信息
- **不计重复**：滚动、平移、闪回旧画面几乎不计
- **断点预算**：一秒内新增信息累计达预算，即追加一张断点帧
- **未见上限**：两张保留帧之间未见的新增信息，始终低于预算
- **分工**：缩略图每格宽 200 像素，承担主线与大字；细节由 `vidoc frame` 回取原画面
- **用量**：主线图竖屏每分钟约 6100 token，横屏约 2150 token

</details>

<br>

<h1 id="development">🔧 开发</h1>

开发、测试与发版同样以命令完成，于源码目录内运行：

| 命令 | 用途 |
| :--- | :--- |
| `uv run vidoc …` | 以当前代码运行 |
| `vidoc dev check` | 全部门禁：测试、lint、格式、类型、依赖规则 |
| `vidoc dev check --whisper` | 另含真模型转写测试 |
| `vidoc dev release X.Y.Z` | 发版：定版更新日志、改版本号、跑门禁、提交、打 tag、推送、建 Release |
| `vidoc update` | 全局命令同步至当前源码 |

- **测试素材**：系统 ffmpeg 现场合成
- **真模型测试**：使用 `vidoc speech` 已下载的模型，以 macOS `say` 合成人声
- **更新日志**：改动随时记入 [`CHANGELOG.md`](CHANGELOG.md) 的「## 未发布」，发版时定为该版本并作为 Release 说明
- **发版核对**：须在 main、工作区干净、与远端一致；任何一步不满足即停下

<br>

<h1 id="docs">📄 文档</h1>

- [需求](docs/design/requirements.md)：范围、输入、"看全"的粒度
- [架构](docs/design/architecture.md)：产物与模块边界、流水线、取帧规则、实测依据
- [横评设计](docs/benchmark/design.md)：测法、口径与决策
- [横评第一轮](docs/benchmark/r1.md)：四家客户端、三道题的完整数据
- [更新日志](CHANGELOG.md) · [许可证 MIT](LICENSE)
