# vidoc 横评：设计与决策

> 状态：讨论中，2026-12-17 开始。横评以本文件为唯一依据，架构文档只引用这里。已定的写在"已定"，没定的写在"待定"；讨论中改了什么，直接改本文件。

## 1. 要回答什么

vidoc 的定位是 AI 的基础设施：让能看图的 agent 更好地理解视频。

横评要回答：同一套组合（同一个客户端、同一个模型、同一个推理档位），装了 vidoc 和没装相比，看同一支视频、答同一个问题，是更快、更好，还是更省，差多少；哪类视频、哪类问题上没有改善，甚至变差。

这不是科研，目的是适当验证：每格只跑一次，不设标准答案、不打分，把数据和会话轨迹完整列出来，看有没有优势。对外怎么说以横评结果为准（架构文档决策 13）；三个方向里哪个成立，测完再定。

## 2. 预设（待验证）

以下预设来自用户自己用 Claude Code 分析视频时的体验。这些都是 vidoc 想解决、此前没人解决的问题：

- **更快**：分析方向明确，照地图由粗到细，不用四处碰壁。
- **更细、更好**：取样手段多（逐秒浏览、连续帧、裁切、放大一段声音、转写）。没有 vidoc 时，agent 容易靠猜，或者平均取几帧，细节不够。
- **更干净**：产物统一收在 `~/.vidoc`，不会散落在各个 agent 自己定的目录里。
- **强配置是强化，弱配置是睁眼**：对 Claude Code + Opus 5.5 这类最强的组合，vidoc 是上面几点的强化；对稍弱的组合，没有 vidoc 时它基本看不了视频，装上才算睁开眼睛。

已有的迹象说明这些预设并非理所当然（第 12 节）：18 秒的短视频上，没加载 vidoc 的会话自己用 ffmpeg 抽 6 帧，更快也更省，回答基本持平，只是没有时间线。

## 3. 参评组合（第一批）

| 代号 | 客户端 | 模型与推理档位 | 为什么选 |
|---|---|---|---|
| a | Claude Code | Opus 5.5，effort xhigh | 成熟、公认很强的配置 |
| b | Codex | 6.3 Astra，effort ultra | 同上 |
| c | Antigravity | Gemini 4 Neon，effort xhigh | 同上 |
| d | pi agent（开源） | 豆包，型号和档位待定 | 很有限的配置：工具几乎只有读写，模型能力中等。用来看 vidoc 在弱配置上是不是明显的强化 |

- **入选条件**：能看图。模型要接受图片输入，客户端也要能把图片交给模型。
- **模型名**：以客户端里实际显示的为准。每次运行都从会话记录读出实际用的模型和档位，不只看配置。
- **pi**：默认工具是 read、write、edit、bash，能执行 vidoc 命令。冒烟核实：read 能把图片交给模型；有 skill 机制，`~/.agents/skills` 里的 skill 会列进系统提示，模型自己用 read 读正文。

## 4. 对照怎么做

- **每个组合各跑两组**：不装 vidoc、装 vidoc。两组的差别只有"装不装 vidoc 和它的 skill"，其余由环境层统一给（第 5 节）。
- **视频、问题、模型、档位、限时完全一样**，提示里都不提 vidoc。
- **只比同一个组合的两组，不在组合之间排名**：各家算 token 的方法不同（分词、图片怎么计价），耗时也受各家服务端快慢影响，跨组合比较没有意义。
- **装 vidoc 的组要记下 vidoc 有没有真被用上**：skill 是否加载、跑了哪些 vidoc 命令。没用上的单独标出来，这时两组其实没有区别。

## 5. 环境层：公用的内核

每次运行的环境由一层公用的代码搭好，四家都用这一层，各家不自己装；适配器只管各家自己的怪癖（第 8 节）。环境层管：

- **机器上的工具**：两组都有 ffmpeg 和 Python，和一台普通开发机一样。拿掉它们就成了 vidoc 对"什么都没有"，不公平。
- **vidoc 和它的 skill**：只在装 vidoc 的组里装上；不放豆包密钥，转写只有本地 whisper，各组合条件一样，也不产生费用。
- **干净的客户端配置**：只留登录，不带用户的全局指令、别的 skill、MCP 和记忆。本机全局装了很多 skill，有的本身就会抽帧看视频（如 `ae-lecture-learn`、`ae-yt-to-notes`），会混进不装 vidoc 的组。
- **每次运行彼此隔离**：新的空工作目录，里面只放视频；新会话；独立的 VIDOC_HOME，不吃上一次留下的缓存。转写模型这类一次性安装预先放好，不算进每次运行的时间。

### 5.1 怎么搭（四家两组冒烟已跑通，待确认）

在本机跑，复用各家已有的登录，不重新登录。每次运行一个目录，这次运行的 HOME 也在里面：b、c、d 三家的配置和状态都落在这个 HOME 里，本机的全局指令、skill、插件、MCP、hooks、记忆自然都读不到。a 组的登录绑在用户现有的配置目录上，只能沿用那个目录，改用 Claude Code 自带的开关把这些关掉。各家自带的 skill、工具和插件照常保留，属于产品默认（5.2）。

**一次运行的目录** `/Users/Shared/agent-runs/<随机编号>/`，跑完整个挪到 `bench/results/<编号>/`（不进 git）：

- `work/`：工作目录，只放视频，文件名中性（`clip.mp4`）。
- `home/`：这次运行的 HOME。开始时只有接登录用的软链和登录 shell 的 PATH 设置，装 vidoc 的组另有 skill。
- `tmp/`：TMPDIR。
- `bin/`：工具箱，PATH 的第一个目录。
- `vidoc-home/`：VIDOC_HOME，只有装 vidoc 的组用。
- `raw/`：实时输出（每行配上到达时间）、stderr、新增文件清单、vidoc 调用记录、统一格式的轨迹和汇总。

放在 `/Users/Shared` 而不是家目录：工作目录往上每一级都可能被客户端当成项目读进去，如 CLAUDE.md、`.agents/skills`。pi 会从工作目录逐级往上找 `.agents/skills`，而家目录下的 `~/.agents/skills` 放着全部 AE skill 和 vidoc。`/Users/Shared` 往上到根目录都没有这类文件。目录名不带 vidoc：路径会出现在 agent 看到的环境信息里，不装 vidoc 的组不该从路径上得到提示。

**各家怎么接登录**：

| 组合 | 配置和状态 | 登录怎么接 | 依据 |
|---|---|---|---|
| a Claude Code | 沿用 `CLAUDE_CONFIG_DIR=~/.claude-jivu` | `~/Library/Keychains` 软链进这次的 HOME。登录按配置目录存在钥匙串里，换新配置目录就读不到；Claude Code 又按 HOME 找钥匙串 | 实测：临时 HOME 下不软链显示未登录，软链后显示已登录（max 订阅）。`--bare` 不认订阅登录；`--restricted` 会拿掉执行命令的工具 |
| b Codex | `CODEX_HOME=home/.codex` | `auth.json` 软链到本机那份 | 冒烟跑通 |
| c agy | `home/.gemini/` | 令牌文件 `antigravity-oauth-token` 软链到本机那份。agy 写令牌时会换成自己的文件，收尾时删掉，不跟结果归档 | 冒烟跑通，本机那份没动 |
| d pi | `--agent-dir home/.pi/agent` | 火山方舟的 key 启动时从 `~/.config/ark.env` 读进环境变量；`models.json` 里只写 `$ARK_API_KEY` 的引用，key 不落盘、不进命令行参数 | 冒烟跑通 |

pi 装在 `bench/node_modules`，版本锁在 `package-lock.json`，不装进全局。

**a 组关掉了什么**：沿用的配置目录里有用户的 112 个 skill、20 个自定义 agent、插件、hooks、CLAUDE.md 和 MCP。

- `--setting-sources project,local`：不读用户级设置，hooks、插件、env、权限都不生效；用户级的 skill 和自定义 agent 也一并不加载；
- CLAUDE.md：`CLAUDE_CODE_DISABLE_CLAUDE_MDS=1`；自动记忆：`CLAUDE_CODE_DISABLE_AUTO_MEMORY=1`；
- MCP：`--strict-mcp-config`，不给 `--mcp-config`；账号上的连接器：`ENABLE_CLAUDEAI_MCP_SERVERS=false`；
- 会话不写进配置目录：`--no-session-persistence`、`CLAUDE_CODE_SKIP_PROMPT_HISTORY=1`，以实时输出为准。

冒烟里开头的 `system/init` 事件：MCP 0 个；插件只有 7 个 `cc-plugin-*@builtin`（Claude Code 自带）；skill 只有自带的 20 个，装 vidoc 的组多一个 vidoc；agent 只有自带的 6 个。适配器每次逐项核对，出现用户的 skill、非自带的插件或 MCP，就记进这次运行的问题清单。

用户的配置目录里仍会留下少量记录：`.claude.json` 里每个工作目录一条；`rm-guard/` 下每个会话一个几 KB 的目录。后者不在用户的设置、插件和 AE 里，推测是 Claude Code 自带，没在文档里核实。全部跑完后统一清理。

**Codex 令牌**：从源码 `codex-rs/login/src/auth/manager.rs`、`storage.rs` 读到，它只在访问令牌到期前 5 分钟内刷新，刷新时写新文件再改名，刷新后旧令牌作废（`refresh_token_reused`）。新令牌只会写进这次运行的目录，本机就会被登出。所以：

- 开跑前查访问令牌的剩余时间，不足 3 小时就停下，请人在本机跑一条 codex 命令续上；
- 收尾时如果软链已被换成新文件（刷新过），把新令牌写回本机那份。

本机这份令牌 2026-12-23 到期，正常 10 天一换。

**机器工具**：

- PATH 是工具箱 `bin/` 加系统目录。`bin/` 里是 ffmpeg、ffprobe、python3、pip3、node、npm、npx、git、curl、jq 的软链（本机没装 rg）。不给 brew，免得 agent 往本机装东西；`pip install --user` 和各种缓存都落在这次的 HOME 里。
- **登录 shell 会改 PATH**：macOS 的 `/etc/zprofile`、`/etc/profile` 经 path_helper 把系统目录排到最前，再加回 `/opt/homebrew/bin`。Codex 用 `zsh -lc` 跑命令，第一次冒烟里它的 `python3` 成了系统自带的 3.9，brew 装的工具也都拿得到。所以在这次的 HOME 里放 `.zprofile`、`.bash_profile`、`.profile`，登录 shell 读完系统配置后把 PATH 改回来。
- **环境探针**（`vidoc-bench smoke --task probe`）：让 agent 用自己的命令工具原样跑一条命令。四家核对过：`python3`、`ffmpeg`、`vidoc` 都是工具箱里那份，Python 3.14.5，没有 brew。每家还会在 PATH 最前加一个自己的目录：Codex 的 `codex-path`、Claude 的 `rm-guard`、agy 和 pi 各自的 `bin`。

**客户端底座**：每次运行都是全新的 HOME，客户端会当自己是第一次启动，把从网上下载的东西重下一遍。Codex 每次约 57 MB：10 个官方推荐插件、应用工具列表、模型列表。而且它是在后台边跑边下，下不下得完要看这次运行多长，各次运行能用上的插件也就不一样。所以环境层给每家存一份底座（`bench/.cache/clients/<哪家>/`），只放适配器声明的纯缓存（`Client.warm`），会话记录、状态库这些每次运行自己的东西不放：

- Codex：`plugins/cache`、`cache/`、`models_cache.json`；
- pi：Node 的编译缓存；
- agy 每次只有约 1.6 MB，而且不是下载来的；Claude 的配置目录沿用本机。这两家都不需要底座。

做法：

- 运行前用 APFS 克隆（`cp -c`）放进去：瞬间完成，不占额外空间，每次运行各拿一份，互不影响；
- 运行后把这次的版本挪回底座：客户端更新了缓存，下次就用新的；归档里也不再带这部分；
- 底座是跑着跑着攒齐的。Codex 的插件在后台下载，一次可能下不全，实测第 3 次才齐。正式跑之前，每家先跑几次探针，跑到汇总里的 `client-warm` 为 0 为止。

实测：Codex 底座齐了以后，探针运行在底座路径下新增 0 个文件，归档从约 59 MB 降到约 1.3 MB；加载的 skill 和应用与没有底座时完全一样。pi 从第二次起直接复用 Node 的编译缓存。

**装 vidoc 的组多出来的**：

- PATH 里的 `vidoc` 是一层记账的包装：记下每次调用的参数、起止时间和退出码，再交给全局的 vidoc。vidoc 自己花的时间从这里来，和客户端无关。
- `VIDOC_HOME=vidoc-home`：`models/` 软链到 `~/.vidoc/models`，转写模型预先放好；`skill/` 从 `~/.vidoc/skill` 拷一份，跟着结果归档，记下当时的 skill 版本；不放 `keys/`，只能用本地 whisper。
- skill 按各家的方式装：
  - Claude：项目级 skill `work/.claude/skills/vidoc`。不读用户级设置时，用户级的 skill 目录也不读，只能放项目级；
  - Codex 和 pi：`home/.agents/skills/vidoc`；
  - agy：在 `home/.gemini/config/skills.json` 里登记 `vidoc-home`。软链进 `~/.gemini/config/skills/` 的 skill 读不到正文，见架构文档 1.2。
- 冒烟里四家装 vidoc 的组都先读了 SKILL.md 正文，再跑 vidoc 命令。

**权限**：四家都用全部放行的方式跑：Claude 和 agy `--dangerously-skip-permissions`，Codex `--dangerously-bypass-approvals-and-sandbox`，pi 本来就不问。理由有两条：无人值守时没人点批准；各家沙箱的拦法不同，比如 agy 每条 vidoc 命令都会先在沙箱里失败一次，见架构文档 1.2。横评比的是看懂视频，不比批准流程。代价是 agent 能动本机文件，靠运行目录和 PATH 降低风险，事后从轨迹和新增文件查它有没有装东西、有没有写到运行目录以外。

**提示**：四家同一份，只在 `task.py` 里拼：问题、视频文件名，加一句"不要派任何子 agent（subagent），所有工作由你自己完成。"。子 agent 的用量和轨迹各家记法不同，有的记不全。轨迹里出现派子 agent 的调用，记进问题清单。

**并发**（还没做）：一个订阅一条线，线内一次只跑一个，四条线同时跑。同一个组合的两组在同一条线里交替跑。

**干净程度怎么量**：

- 运行前后对比 `work/`、`home/`、`tmp/`、`vidoc-home/`。新增文件分四类：
  - 底座路径下的（`client-warm`）：底座齐了应该接近 0，不为 0 说明这次运行还在下载；
  - 客户端每次运行自己的状态（`client-state`）：适配器声明，如 `home/.codex`、`home/.gemini`、`home/.pi` 下的会话记录和状态库；
  - 系统缓存（`system-cache`）：macOS 自带 Python 的字节码缓存；
  - 其余才算 agent 留下的，按区域列出。
- 另外对比 `/private/tmp`，因为 agent 可能写死 `/tmp`：新增的条目如果 `/tmp/<名字>` 出现在实时输出里，就挪进这次运行的 `raw/shared-tmp/`。

**模型和档位**（从记录里核对，不只看配置）：

- a：`--model claude-opus-5-5 --effort xhigh`；init 事件显示 `claude-opus-5-5`，事件里不带档位；
- b：`-m gpt-6.3-astra -c model_reasoning_effort="ultra"`；会话记录的 `turn_context` 显示 `gpt-6.3-astra`、effort `ultra`；
- c：`--model gemini-4-neon-xhigh`，模型名自带档位；init 事件显示同名；
- d：冒烟先用 `doubao-seed-2-2-turbo-261215`，正式用哪个待定。

**会话记录读出什么**：

| 组合 | 读的记录 | token | 交给模型的图和视频 |
|---|---|---|---|
| a | stream-json：assistant 的 `tool_use`、user 的 `tool_result`、`result` 的 `modelUsage` | 输入、缓存读、缓存写、输出；推理不单列，含在输出里 | Read 返回的图片块，路径取自参数 |
| b | `--json` 的 item 和 `turn.completed`；`home/.codex/sessions/` 的会话记录补模型、档位、加载的 skill 和应用 | 输入（已拆出缓存读）、缓存读、输出、推理（含在输出里） | MCP 结果里的图片块；会话记录里另有的 `input_image` 另记一步 |
| c | stream-json 的 `step_update` 和 `result`；SQLite 里的会话不解析 | 输入、缓存读、输出、推理（含在输出里）；不报缓存写 | `read_file`、`view_file` 读的图片；读视频、音频文件记为整段交给模型 |
| d | `--mode json` 的 `message_end`（每条 assistant 消息带用量）、`tool_execution_start/end` | 输入、缓存读、缓存写、输出、推理（含在输出里） | read 返回的图片块 |

实时输出的每一行都记下到达时间，统一格式里每一步都有时间，不依赖各家事件自带的时间戳。读法改了用 `vidoc-bench reparse <结果目录>` 对着原始记录重算，不用重跑。

**为什么不用容器**：容器隔离最彻底，改了哪些文件一条命令就能列全。不用的原因有三条：

- 各家都要在容器里重新登录，本机的登录接不过去；
- 本机装的 whisper 带 Metal 版本的库，Linux 容器里只有 CPU 版，装 vidoc 的组转写会变慢，和实际用法不符（具体差多少没测）；
- 用户实际就是在本机用这些客户端。

### 5.2 各家自带的看视频能力

冒烟里两家不装 vidoc 也有原生的看视频能力：

- **Codex**：自带的应用 `codex_apps` 里有 `video_understanding`。`get_metadata` 把视频传上去，返回 `sediment://` 引用；`video_view` 按指定的帧率和分辨率返回帧，冒烟里是 2 fps、8 帧。不装 vidoc 的组就是这样答题的。
- **agy**：Gemini 用 `read_file` 直接读视频文件，整段交给模型。
- Claude Code 和 pi 没有这类能力，只能自己抽帧。

这是产品默认，保留，不拿掉。环境层只统一机器工具，不削掉客户端自带的能力；原生能力也是对比的一部分。报告以会话轨迹为主线（第 9 节），原生看视频就是轨迹上的一步，不另作处理。统一格式里把"整段读视频、音频"单独记一项（`media_read`），和看图分开。

### 5.3 冒烟结果

素材是 4 秒合成视频（每秒一种纯色，配 440 Hz 的音），问"依次出现了哪几种颜色、各在第几秒"。只为跑通链路，题太简单，各项数字不作比较。下面是代码定稿后四家两组完整重跑的一轮，8 次都答对、退出码 0、问题清单为空。这一轮在加客户端底座之前，Codex 的两次运行仍在后台下载插件。

| 组合 | 不装 vidoc 怎么看的 | 装 vidoc 怎么看的 |
|---|---|---|
| a Claude | ffmpeg 把每帧缩成 1 个像素读颜色，没看图 | 读 SKILL，`vidoc info`、`frame`、`browse`，看 1 张图，再用 ffmpeg 核对 |
| b Codex | 自带的 `video_understanding` 上传视频、取帧，看 16 张图；再用 ffmpeg 读像素 | 读 SKILL，`vidoc info`、`browse`，看 1 张图 |
| c agy | `read_file` 整段读视频，再用 ffmpeg 读像素 | 读 SKILL，`vidoc info`、`browse`、两次 `frame`，看 3 张图 |
| d pi | ffmpeg 抽帧存进工作目录，看 5 张图；想用 cv2、numpy 没装，碰壁 1 次 | 读 SKILL，`vidoc info`、`browse`、两次 `frame`，看 2 张图；碰壁 1 次 |

另外，环境探针（`--task probe`）四家各跑一次，核对 PATH（5.1）；客户端底座用 Codex、pi 的探针各连跑几次核对（上文）。

## 6. 视频和问题

视频由用户提供，十几支，来自抖音、B 站，有些做过简单的预处理。

| 类别 | 主要考察 |
|---|---|
| a. 炫酷剪辑 | 很复杂的帧率和画面变化，如闪切、变速 |
| b. 长纪录片、讲课 | 长时 |
| c. 日常生活 | 自由度 |
| d. 去掉声音的说话视频（压测） | 只靠画面能不能还原说了什么 |

- **skill 里写了内容或数字的片子不用**：评测时 agent 能看到的只有拷进去的 skill，写在里面就等于提前看到答案。例如 `remake.md` 写了那支参考片的 97.06 BPM 和镜头数；`audio.md`、`speech.md` 写了 promo-3 的 BPM 和 rap 的时间段。
- **调 vidoc 时用过、skill 里没写的可以用**：报告里注明用过，以及 skill 里哪条读法是在它身上总结出来的。这类片子上装 vidoc 的组有主场优势，读数据时要考虑。
- **去掉元数据**：准备素材时去掉文件里嵌的标题、简介这类标签（yt-dlp 下载时常会写进去），agent 跑 ffprobe 就能看到；文件名也换成中性的。
- **d 类**：音轨整条删掉，不是调成静音；画面上有字幕的话，答案就在画面上了。

**已定的片子**：

| 片子 | 类别 | 备注 |
|---|---|---|
| 2026 LCK 纪录片 Gen.G 篇（B 站，中字，40:20，1080p） | b | 韩语采访为主，开场和比赛段有英文解说，画面压着中文字幕，快剪多。调 vidoc 时用过：第七轮实测完整分析过一遍；转写的语言问题在它上面验收。`speech.md` 里"韩语采访转成了英文，是引擎认错了语言，加 `--language` 重转"这条读法来自它。文件里没嵌标题和简介，只有一行能看出来自 B 站 |
| 宋浩《高等数学》2.0 版 p73 习题讲解1【向量代数与空间解析几何】（B 站，1:10:34，1080p） | b | 电子板书：印好的题目加手写推导，右下角是老师本人，底部和右侧是固定的章节横幅。讲话没有字幕，讲了什么要靠听，和 LCK 互补。调 vidoc 时没用过。文件里没嵌标题和简介 |

52 分钟的那节课只在本机用，横评会把画面发给四家，不用。

## 7. 记录什么

每次运行记下：

- **时间**：墙钟时间，从发出提示算到最终回答；vidoc 命令本身花的时间另记。
- **token**：按类型分开记，包括输入、缓存读、缓存写、输出、推理；图片另记张数和像素。不折算成钱：多数组合是订阅，以后再按遥测数据折算成额度的百分比。
- **会话轨迹（最重要）**：原始记录原样存一份；另转成统一格式，每一步记时间、工具、参数、输出摘要、看了哪些图，方便跨客户端对照。
- **路径和产物**：取了哪些时刻、看了哪些图、有没有回到原画面核对；工作目录、临时目录在运行前后的差异，即新增了哪些文件、各多大；装 vidoc 的组另存它的 VIDOC_HOME。
- **碰壁**：失败的命令、报错和重试。
- **最终回答**：原样存下。

不设标准答案、不打分。预设和数据的对应：

| 预设 | 看什么 |
|---|---|
| 更快 | 墙钟时间、工具调用次数、碰壁次数 |
| 更细、更好 | 两组的回答并排看；取样的路径：看了多少、看得多细、有没有回到原画面核对 |
| 更干净 | 工作目录、临时目录里留下的文件 |
| 弱配置是睁眼 | d 组两组的回答和轨迹 |

## 8. 框架

要求：模块化、可装载、可并行；用适配器加策略模式，新接一个组合（成熟的商业客户端，或自定义的框架加模型）只需加一个模块。

代码在 `bench/`：单独的 uv 项目，只用标准库，不随 vidoc 安装；唯一的外部依赖是 npm 装的 pi。现在有冒烟（`smoke`，含环境探针）和重读（`reparse`），正式横评的调度还没做。

**一次运行的流程**：

```
vidoc-bench smoke --client <c> --arm <a> [--task smoke|probe]
│
└─ runner.run_once
   ├─ client.preflight()   登录还在、令牌够用
   ├─ layout.create()      /Users/Shared/agent-runs/<id>/  work home tmp bin vidoc-home raw
   ├─ 环境层（四家共用）
   │  ├─ toolbox.stock()   bin/ 放工具软链；PATH = bin/ + 系统目录
   │  ├─ 最小环境变量      HOME TMPDIR PATH LANG USER LOGNAME SHELL TERM
   │  └─ arm.setup()       组（策略）：Plain | WithVidoc
   ├─ 适配器（每家一个）
   │  ├─ client.prepare()  接登录、按自家方式装 skill
   │  └─ client.launch()   无头启动的命令行，加这一家的环境变量
   ├─ toolbox.pin()        登录 shell 读完系统配置后把 PATH 改回来
   ├─ warm.lay()           把这一家的底座克隆进来
   ├─ files 快照（前）     work home tmp vidoc-home，加 /private/tmp
   ├─ 执行                 子进程；逐行收实时输出并记到达时间；超时结束整个进程组
   ├─ client.cleanup()     拆登录桥，无论成败都跑
   ├─ files 对比（后）     新增文件清单、/tmp 认领，写进 raw/
   ├─ warm.collect()       这次的底座版本挪回底座
   ├─ 归档                 整个运行目录挪到 bench/results/<id>/
   └─ summarize()          client.parse() -> 统一格式 -> raw/trajectory.json、raw/summary.json

vidoc-bench reparse <结果目录>  ->  summarize()：读法改了，对着原始记录重算
```

**模块分层**：上层只依赖下层，可以跨层，反过来不行。由 import-linter 检查，接在 CI 里；另有两条：runner 不认具体哪一家，各家适配器互不依赖。

```
1  cli        命令行；只有它（经 clients/__init__ 的登记表）知道有哪几家
    │
2  runner     一次运行的流程；只认 Client 接口
    │
3  clients/   base（Client 接口） <- claude | codex | agy | pi       task（题目、提示）
    │
4  env/       layout | toolbox | arm（两组）| warm（底座）| files     环境层，四家共用
    │
5  record     统一格式：Trajectory、Step、Usage；读实时输出
```

- **环境层** `env/`：公用的内核，见第 5 节。`layout` 建运行目录，`toolbox` 管 PATH，`arm` 是两组（策略），`warm` 管客户端底座，`files` 管前后快照和 `/tmp` 认领。
- **适配器** `clients/`：每家一个，实现同一个 `Client` 接口，只管各自的怪癖：
  - `preflight`：开跑前核对登录；
  - `prepare`：接登录、装 skill；
  - `launch`：无头启动的命令行，模型、档位、权限全部放行；
  - `cleanup`：拆登录桥；
  - `parse`：把原始记录转成统一格式，读出 token、每一步、看了哪些图、最终回答，并核对加载了什么；
  - `state`、`warm`：声明哪些新增文件是客户端自己的状态，其中哪些是能跨运行共用的纯缓存。
- **题目** `task.py`：视频加问题，提示四家共用一份。
- **统一格式** `record.py`：每一步记时间、类型、工具、参数摘要、输出摘要、交给模型的图和整段视频音频、是否出错；外加模型、用量、加载了什么、问题清单、最终回答。
- **新接一家**：加一个适配器，在 `clients/__init__.py` 的登记表里加一行，其余不动。
- **还没做**：调度，即按"组合 × 组 × 视频"展开、每个订阅一条线并行跑；报告。

## 9. 报告

- **以会话轨迹为主线**：轨迹就是工具调用的路径，直观，也最好分析。交给模型的图记下来，不逐张翻看。
- **完整记录整个实验过程**：环境、每次运行的轨迹、日志、数据和回答，也写明已知的偏向。比如 vidoc 的 skill 一直是用 Claude Code 在干净会话里调的，在别的客户端上未必一样好用。
- **README 只讲做得好的地方**，不写实验过程；提到效果时注明测法并指向完整报告（架构文档决策 13）。

## 10. 已定

1. vidoc 的定位：AI 的基础设施，强化能看图的 agent 理解视频。是更快、更好还是更省，横评之后再定。
2. 不是科研：每格只跑一次；不设标准答案、不打分，把数据和会话轨迹列出来，看有没有优势。
3. 第一批四个组合，见第 3 节；入选条件是能看图。
4. 每个组合跑装 vidoc、不装 vidoc 两组，只在同一个组合内比，不在组合之间排名。
5. 两组的差别只有装不装 vidoc：机器工具（ffmpeg、Python）、干净的客户端配置、每次运行的隔离由公用的环境层统一给，各家不自己装；装 vidoc 的组不放豆包密钥。
6. 视频十几支，来自抖音、B 站和简单预处理过的视频，分四类（第 6 节），由用户提供；skill 里写了内容或数字的片子不用，调 vidoc 时用过但 skill 里没写的可以用、报告里注明。
7. 视频会发给四家的模型，用户不介意。
8. 记时间、token、会话轨迹、路径和产物；token 不折算成钱，以后按遥测数据换算成订阅额度的百分比。
9. 框架模块化、可装载、可并行，用适配器加策略模式。
10. 报告完整记录实验过程，包括日志和已知的偏向；README 只讲做得好的地方。
11. 环境层在本机跑，复用各家已有的登录：a 组沿用现有配置目录，不重新登录、不另生成令牌。
12. 提示里四家都明确要求不派任何子 agent。
13. 各家自带的看视频能力（Codex 的 `video_understanding`、Gemini 直接读视频文件）是产品默认，保留（5.2）。
14. 报告以会话轨迹（工具调用的路径）为主线；原生看视频就是轨迹上的一步，不另作处理；交给模型的图记下来，不逐张翻看。
15. a 组留在用户配置目录里的少量记录，全部跑完后统一清理。

## 11. 待定

1. **框架和环境层是否合理、稳定**：四家两组冒烟已跑通（5.1、8），待用户看过架构再定。
2. **d 组**：豆包的型号和档位（冒烟先用 Seed 2.2 Turbo）。
3. **每支视频问什么**：随视频一起由用户给，还是一起拟；一支视频问一个问题、一个会话，还是一次问几个；要不要测"同一支视频的第二个问题"（vidoc 有缓存，第二问会便宜很多，这也是实际用法）。
4. **限时**：每次运行最长多久；超时算没答出来，不从结果里剔除。
5. **代码和结果放在哪**：现在代码在本仓库的 `bench/`，结果在 `bench/results/`（不进 git），待确认。
6. **问题进不进 git**：仓库现在是私有的；放进仓库也会让以后调 skill 的人（和 agent）读到问题。

## 12. 此前的零星观测（每组只跑一次，只作背景）

下面这些是开发 vidoc 时顺手做的对照，每组只跑一次，条件也没对齐，不能当结论。列在这里，是为了设计横评时知道哪些地方可能出现反例。

| 视频与问题 | 装 vidoc | 不装 vidoc 或别的做法 |
|---|---|---|
| 拍工位 18 秒，"我在视频里干啥"（Claude Code） | 35.5 秒，干活新增约 1.1 万 token；回答带时间线，说明没听声音 | 自己用 ffmpeg 抽 6 帧拼成一张，20 秒，约 5400 token；回答说出主要内容，没有时间线 |
| 拍桌面和手表 43 秒，同一个问题（Claude Code） | 约 39 秒，10 次工具，看图 7 张，约 1.77 万 token | 约 48 秒，8 次工具，看图 4 张，约 0.85 万 token；回答质量基本持平。差在 vidoc 取了 4 张原尺寸单帧（每张约 1500 token），它自己截的缩到 900 像素高（每张约 600） |
| 同上一类短视频（agy，Gemini） | 读 skill 后照着走，78 秒，输入约 7.4 万、缓存读约 15.3 万 token | skill 正文读不到时，用文件工具直接读了视频，69.6 秒，token 更少 |
| 同上一类短视频（Codex） | 选了 vidoc，54 秒；回答只有一句话加两段时间，比另外两家粗；输入约 28 万 token，其中约 24.5 万是缓存读，大部分是 Codex 自身环境的开销 | — |
| 拧魔方 58 秒，"还原我的步骤"（Claude Code） | 只用了 browse、主线图和 8 张单帧，大部分判断来自它自己用 ffmpeg 裁到魔方、按每秒 1–8 帧拼的 10 张图（之后 vidoc 加了 `--crop`） | — |
| ToDesk 宣传片 89 秒，"全方位地学习这个参考视频" | Claude + vidoc 192 秒，38 次工具，看图 27 张；说出了两个 Seed 都没说的剪辑细节，自己另用 ffmpeg 和 numpy 分析了声音 | 火山方舟 Seed 2.1 Pro 直接看视频 205 秒、0.43 元；Seed 2.2 Turbo 40.7 秒、0.125 元，听出了配乐和音效。两个 Seed 的段落结构都对，时间差在 1 秒内 |
| 手挡着写"我爱你"，"我写了什么字" | 只认出"我"；要求用尽手段后它另装 OpenCV 追踪笔迹，69 次操作后仍只认出"我"（后两个字一帧都没露出来） | 两个 Seed 也只认出"我" |

- 视频要单独拷进空目录再测：有一次视频放在工程目录里，agent 翻到了旁边的分镜稿和源码，那次作废。
- 副本和原片内容相同，vidoc 会复用原片的产物，地图里可能留着原片的路径，agent 能从路径看出项目名。横评每次用独立的 VIDOC_HOME，就不会碰到这个问题。
