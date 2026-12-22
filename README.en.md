<div align="center">

[简体中文](README.md) · **English**

<br>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/logo-dark.svg">
  <img src="docs/assets/logo.svg" width="112" alt="Vidoc">
</picture>

# Vidoc

<h3>Make Video the Agents' Domain, Once Again.</h3>

Close reading of video for any agent<br>Per-second sheets · Source frames on demand · Sound charts · Transcripts · One directory per video

<br>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/agents-dark.svg">
  <img src="docs/assets/agents.svg" width="464" alt="Works with Claude Code, Codex, Antigravity and Pi">
</picture>

<sub>Works with any agent that can run commands and read images</sub>

<br>

[![Release](https://img.shields.io/badge/release-v1.1.1-blue)](https://github.com/zephyr4123/vidoc/releases/latest) ![Platform macOS](https://img.shields.io/badge/platform-macOS-black?logo=apple) ![Python 3.13 auto-installed](https://img.shields.io/badge/Python-3.13%20%C2%B7%20auto--installed-3776AB?logo=python&logoColor=white) ![Any agent](https://img.shields.io/badge/agents-any-success) ![No video model required](https://img.shields.io/badge/video%20model-not%20required-orange) [![License MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

[Positioning](#positioning) · [Cases](#cases) · [Benchmark](#benchmark) · [Quick start](#quick-start) · [Commands](#commands) · [Artifacts](#artifacts) · [Principles](#principles) · [Development](#development)

<br>

<a href="https://kineto.zephyrxiang.com/renders/vidoc-promo/vidoc-promo-875c0c4b0200.mp4"><img src="docs/assets/film.webp" width="92%" alt="Film preview: five frames gather into the Vidoc mark, a video unrolls into a timeline, the picture breaks into a prompt and grows back as a new picture, then four cases side by side; click to watch the full film"></a>

<p><sub>▶ <a href="https://kineto.zephyrxiang.com/renders/vidoc-promo/vidoc-promo-875c0c4b0200.mp4"><b>Watch the film</b></a> · 2:04 · with sound, captions in Chinese<br><a href="https://kineto.zephyrxiang.com/renders/vidoc-promo/vidoc-promo-875c0c4b0200.mp4#t=23.6">0:24 Browse</a> · <a href="https://kineto.zephyrxiang.com/renders/vidoc-promo/vidoc-promo-875c0c4b0200.mp4#t=31.5">0:31 Source frames</a> · <a href="https://kineto.zephyrxiang.com/renders/vidoc-promo/vidoc-promo-875c0c4b0200.mp4#t=39.3">0:39 Sound charts</a> · <a href="https://kineto.zephyrxiang.com/renders/vidoc-promo/vidoc-promo-875c0c4b0200.mp4#t=44.5">0:44 Transcripts</a> · <a href="https://kineto.zephyrxiang.com/renders/vidoc-promo/vidoc-promo-875c0c4b0200.mp4#t=61">1:01 Prompt from video</a> · <a href="https://kineto.zephyrxiang.com/renders/vidoc-promo/vidoc-promo-875c0c4b0200.mp4#t=70.8">1:11 Cases</a></sub></p>

</div>

<br>

<h1 id="positioning">🧭 Positioning</h1>

Agents can already understand video: extract frames, tile them, read them one by one. The gaps lie elsewhere:

| Today | Vidoc |
| :--- | :--- |
| **No direction**: no clear starting point; sampling varies run to run | **Coarse to fine**: browse per second → locate the second → pull source frames |
| **Uniform sampling**: brief changes slip through; conclusions rest on guesswork | **Change-driven sampling**: new information measured per frame; more frames where the picture changes |
| **Scattered artifacts**: scripts and frames spread across directories | **Kept together**: one directory per video, easy to view, reuse and remove |

> Writing code is already an agent's instinct. Vidoc aims to make video understanding one as well — install and use.

### Design philosophy

**CLI first**: in use and in development alike, the agent is the primary user.

- **Commands as the interface**: every capability is a command, shared by people and agents
- **Non-interactive**: no prompts, no waiting for input; bulk deletion requires an explicit `--yes`
- **Output as guidance**: every run reports where its artifacts are and what comes next; failures exit non-zero with the reason stated
- **Development included**: testing, gates and releases are commands too (`vidoc dev`), with no separate scripts

### Features

| Agent-agnostic | No fixed pipeline | Any kind of video | Traceable |
| :--- | :--- | :--- | :--- |
| CLI plus a skill<br>For any agent<br>No video model | Focused commands<br>Chosen by the agent<br>Per question | Editing templates<br>Fast-cut edits<br>Documentaries<br>Lectures<br>Everyday footage | Indexed and timed<br>Back to the source |

<br>

<h1 id="cases">🎬 Cases</h1>

**A higher ceiling**: once a video is understood precisely, learning its techniques or remaking it follows naturally.

**Video prompt reverse-engineering**: under every great AI video, someone asks for the prompt.<br>With Vidoc, an agent recovers it shot by shot: subject, framing, camera, light, rhythm.<br>Hand it to a video model to reproduce the shots.

The cases below are examples of how the pieces combine; more will follow.<br>Original on the left, result on the right, playing in sync.

### Forbidden City · 2D cel-shaded action

<a href="https://kineto.zephyrxiang.com/assets/96/96ad405bd7cd33be4eec810d2b5e1eb1d1b8de47e396433825fddcb51d668a66.mp4"><img src="docs/assets/cases/zijincheng-2d-action.jpg" width="100%" alt="The Douyin original on the left and the remake on the right, at two matching moments; click to watch side by side"></a>

<p align="center"><sub>45 s · 1080p · 11 shots · 4 impact frames · 2D cel-shaded action remake · <a href="https://kineto.zephyrxiang.com/assets/96/96ad405bd7cd33be4eec810d2b5e1eb1d1b8de47e396433825fddcb51d668a66.mp4">Watch side by side</a></sub></p>

| Step | How |
| :--- | :--- |
| **1. Read** | Vidoc reads 11 shots, 4 impact frames, flight paths and cloth motion; locates the music loop |
| **2. Generate** | One pixel-level prompt reversed for a 45 s base with Kling 4.5 Preview, plus 2 local reshoots |
| **3. Cut** | Retimed to every cut at 24 fps in FFmpeg with original music and SFX mixed; Vidoc checks each frame |

- **Original**: 2D cel-shaded action animation by 一方禁行X on Douyin ([source](https://www.douyin.com/video/7719430738085334649)); the soundtrack is *Meiyo to Songen* (by 相思. on Douyin), as used in the original
- **Tools**: Vidoc to read and check · Kling 4.5 Preview to generate · Python and FFmpeg to cut and mix

### Battlefield 1 · The Final Assault

<a href="https://kineto.zephyrxiang.com/assets/da/daeb6c0a7a32f3d4c1f776a0b18695ca8890a36aa4df7bcbf402653095370e79.mp4"><img src="docs/assets/cases/zhandi1-zuihou-gongshi.jpg" width="100%" alt="The Douyin original on the left and the remake on the right, at two matching moments; click to watch side by side"></a>

<p align="center"><sub>55 s · 1080p · 5 parts · 7 generated clips · split-screen, slash and strip transitions · <a href="https://kineto.zephyrxiang.com/assets/da/daeb6c0a7a32f3d4c1f776a0b18695ca8890a36aa4df7bcbf402653095370e79.mp4">Watch side by side</a></sub></p>

| Step | How |
| :--- | :--- |
| **1. Read** | Vidoc reads cuts, letterboxing and per-strip grading; finds the music in the full song, isolates the voices |
| **2. Generate** | Prompts per part reversed from the reading; 7 clips generated with Kling 4.5 Preview |
| **3. Cut** | Layout, transitions, subtitles and labels rebuilt in code, original voices mixed in; Vidoc checks each frame |

- **Original**: Battlefield 1 "Final Assault" montage by 超级无敌权限大王 on Douyin ([source](https://www.douyin.com/video/7556458359013018931)); the soundtrack is The King, as used in the original; the voices are taken from the original
- **Tools**: Vidoc to read and check · Kling 4.5 Preview to generate · Python and FFmpeg to composite and mix

### The Great Crusade · mask beat sync

<a href="https://kineto.zephyrxiang.com/assets/be/be6b9513abae555a15d78fdf466560c4f04a4b9e2e095eca360ae4ce5f994b3f.mp4"><img src="docs/assets/cases/dayuanzheng-mask.jpg" width="100%" alt="The Douyin original on the left and the remake on the right, at two matching moments; click to watch side by side"></a>

<p align="center"><sub>11 s · 1080p · 15 paintings · 4 mask reveals · <a href="https://kineto.zephyrxiang.com/assets/be/be6b9513abae555a15d78fdf466560c4f04a4b9e2e095eca360ae4ce5f994b3f.mp4">Watch side by side</a></sub></p>

| Step | How |
| :--- | :--- |
| **1. Read** | Vidoc reads every frame: 180 BPM, 8-beat cycles, cuts on beats and half-beats |
| **2. Generate** | One pixel-level prompt reversed from the reading; generated with Kling 4.5 Preview |
| **3. Cut** | Retimed in code to the original cuts, original sound added; Vidoc checks each frame |

- **Original**: mask beat-sync edit by 大贤者贝利萨留考尔 on Douyin ([source](https://www.douyin.com/video/7715859739917558961)); the soundtrack is its original sound
- **Tools**: Vidoc to read and check · Kling 4.5 Preview to generate · FFmpeg to align to the beat

### Ice and Melt (冰与熔)

<a href="https://kineto.zephyrxiang.com/assets/6d/6dc30f12bb2fd0cf9295b0b2c060731d353dc9558ec9bc593b268895797cb646.mp4"><img src="docs/assets/cases/bing-yu-rong.jpg" width="100%" alt="The Douyin reference on the left and Ice and Melt on the right, at two matching moments; click to watch side by side"></a>

<p align="center"><sub>21 s · 1080p · 44 shots · photoreal sci-fi montage · <a href="https://kineto.zephyrxiang.com/assets/6d/6dc30f12bb2fd0cf9295b0b2c060731d353dc9558ec9bc593b268895797cb646.mp4">Watch side by side</a></sub></p>

| Step | How |
| :--- | :--- |
| **1. Read** | Vidoc reads a Douyin reference: two parts, flash cuts, a cut per beat, cold to warm |
| **2. Generate** | Storyboard and prompts reversed from the reading; generated with Kling 4.5 Preview |
| **3. Cut** | Every shot trimmed to the beat in code; Vidoc checks each shot |

- **Reference**: sci-fi montage by 一帧宇宙 on Douyin ([source](https://www.douyin.com/video/7641961008700919066)); only the techniques are borrowed, the content is new; the soundtrack is the reference's original sound
- **Tools**: Vidoc to read and check · Kling 4.5 Preview to generate · Kineto (Remotion) to cut

<sub>The originals on the left belong to their authors and are shown for comparison with attribution; rights holders may request removal via an issue.<br>Method: [`skill/remake.md`](skill/remake.md) (in Chinese).</sub>

<br>

<h1 id="benchmark">📊 Benchmark</h1>

Same task, same agent, one run with Vidoc and one without.

<p align="center"><img src="docs/assets/trajectory.en.svg" width="100%" alt="Tool-call timeline: 33 self-built steps without Vidoc, 6 with Vidoc, answered 114 seconds earlier"></p>

<p><sub>Every tool call made by Claude Code + Opus 5.5 while breaking down a 16-second editing template<br>Self-built steps: Bash calls outside Vidoc — running FFmpeg, writing scripts, arranging files</sub></p>

**Claude Code + Opus 5.5 · two fast-cut editing clips**

| Metric | Four-split beat sync (0:16) | Mask beat sync (0:11) |
| :--- | :--- | :--- |
| Time | 523 → 409 s (−22%) | 586 → 362 s (−38%) |
| Self-built steps | 33 → 6 | 31 → 3 |
| Cache-read tokens | 2.56M → 1.88M (−27%) | 3.59M → 1.65M (−54%) |
| Tool errors | 1 → 0 | 1 → 0 |
| New files | 891 scattered in the run directory → 88 in `~/.vidoc` | 347 scattered in `/tmp` → 86 in `~/.vidoc` |

- **Codex + gpt-6.3-astra**: faster on all three tasks (−9%, −23%, −7%)
- **Full data**: four clients, three tasks, including results where Vidoc did not help — see the [benchmark report](docs/benchmark/r1.md) (in Chinese)

<br>

<h1 id="quick-start">🚀 Quick start</h1>

**1. Install**

```bash
git clone https://github.com/zephyr4123/vidoc.git && cd vidoc
sh install.sh
```

- Open a new terminal and `vidoc` is ready
- No Python or uv needed beforehand
- Program, dependencies, models, keys and artifacts all live in `~/.vidoc/`

**2. Connect an agent**

Send this to your agent:

> Run `vidoc skill` and follow its instructions to install Vidoc as a global skill.

**3. Ask**

Ask about any local video or audio file, for example:

> Break down the editing of `~/Downloads/ref.mp4` in detail, matching every cut to the beat.

- **Update**: `vidoc update`
- **Uninstall**: `vidoc uninstall --yes` removes `~/.vidoc/` (keys included), the PATH entry and the skill links

<br>

<h1 id="commands">🧰 Commands</h1>

| Command | Purpose | Output |
| :--- | :--- | :--- |
| `vidoc info` | Basics: duration, picture, codecs, tracks, subtitles | Map `README.md` |
| `vidoc browse` | Browsing: one cell per second, extras on change | `main/` · `extra/` |
| `vidoc frame` | Source frames: single, consecutive, cropped, overview | `detail/` |
| `vidoc audio` | Sound charts: loudness, bands, onsets, tempo | `audio/` |
| `vidoc speech` | Transcripts: local whisper or cloud Doubao, timed | `speech/` |
| `vidoc replay` | Verification: what the agent sees, beside the source | `replay/` |
| `vidoc list` · `rm` · `clean` | Archive: list, remove one, remove all | — |

<details>
<summary>Full usage</summary>

```bash
vidoc info video.mp4
vidoc browse video.mp4                              # --budget sets the breakpoint budget (default 3000; lower keeps more frames)
vidoc frame video.mp4 0:05 0:05-2 0:17.5 0:14..0:16 # main cell, extra cell, exact time, consecutive frames (up to 30 per sheet)
vidoc frame video.mp4 0:36..0:39 --crop 0.2,0.37,0.91,0.85
                                                    # crop: top-left and bottom-right as fractions of the source frame
vidoc audio video.mp4 0:44..0:50                     # overall loudness, per-minute chart and per-second table, zoomed range
vidoc audio video.mp4 0:16.4..0:18 --grid 112.81@0:00.401
                                                    # mark a chosen tempo candidate on the zoomed chart and table
vidoc audio music.mp3                                # audio files: same charts and tempo candidates
vidoc speech video.mp4                               # local whisper, offline; first run downloads a ~488 MB model
vidoc speech video.mp4 1:20..1:45                    # transcribe the given ranges separately, saved as a second copy
vidoc speech video.mp4 --engine doubao --language ko # cloud Doubao with a set language; audio is uploaded to Volcengine, billed by duration
vidoc replay video.mp4
vidoc list
vidoc rm video.mp4                                   # remove this video's products; a name from vidoc list also works
vidoc clean --yes
```

- **Doubao key**: `~/.vidoc/keys/doubao.env`, one line `VOLC_SPEECH_API_KEY=…`, mode 600
- **Doubao service**: enable Recorded-Audio Recognition 2.0 in the Doubao Speech console; Volcengine Ark keys do not work
- **Default engine and language**: `[speech]` in `~/.vidoc/config.toml` (`engine`, `language`)
- **Video formats**: any local video FFmpeg can decode, such as MP4, MOV, MKV, WebM, AVI, GIF
- **Audio formats**: MP3, WAV, M4A, FLAC and more, for `info`, `audio` and `speech`
- **Online videos**: download first

</details>

<br>

<h1 id="artifacts">🗂 Artifacts</h1>

<div align="center">

<img src="docs/assets/hero.en.png" width="92%" alt="A 16-second video processed by Vidoc: per-second sheets, consecutive frames and sound charts, stored in one directory">

<p><sub>Sample footage: Douyin template "权威四分屏淘汰入场卡点模板" (<a href="https://www.douyin.com/video/7714743414205485939">source</a>)</sub></p>

</div>

One directory per video, all under `~/.vidoc/videos/`:

```text
~/.vidoc/videos/<name>-<first 8 of fingerprint>/
├── README.md   Map: source, codecs and tracks; what exists, what is missing and how long it takes
├── main/       Main sheets: one cell per second (its last frame), each labeled with time
├── extra/      Extra sheets: only for seconds in which the picture changes again
├── detail/     Source frames: extracted on demand by vidoc frame
├── audio/      Sound: aligned audio, one chart and one per-second table per minute
├── speech/     Transcripts: one sentence per line with start and end
└── .state/     Internal state
```

- **One timeline**: picture, sound and transcript share one origin and notation; any time goes straight into `vidoc frame`
- **Incremental reuse**: videos recognized by content, renaming included; unchanged steps are skipped
- **Reading guide**: the global skill (`~/.vidoc/skill/SKILL.md`), referenced at the top of every map

<br>

<h1 id="principles">⚙️ Principles</h1>

<details>
<summary>Change-driven sampling</summary>

- **Measuring information**: thumbnails re-encoded with x264; the byte count is the new information
- **Repetition ignored**: scrolling, panning and flashbacks to earlier shots cost almost nothing
- **Breakpoint budget**: once new information within a second reaches the budget, another frame is kept
- **Bounded gaps**: unseen new information between two kept frames always stays below the budget
- **Division of labor**: 200 px cells carry the storyline and large text; details go back to the source via `vidoc frame`
- **Cost**: main sheets take about 6,100 tokens per minute for portrait, about 2,150 for landscape

</details>

<br>

<h1 id="development">🔧 Development</h1>

Development, testing and releasing are commands as well, run from the source directory:

| Command | Purpose |
| :--- | :--- |
| `uv run vidoc …` | Run the current code |
| `vidoc dev check` | All gates: tests, lint, format, types, imports |
| `vidoc dev check --whisper` | Plus the real-model transcription test |
| `vidoc dev release X.Y.Z` | Stamp changelog, bump version, gate, tag, push, publish |
| `vidoc update` | Sync the global command with the source |

- **Test footage**: synthesized on the spot with the system ffmpeg
- **Real-model test**: uses the model downloaded by `vidoc speech`; speech synthesized with macOS `say`
- **Changelog**: record changes under `## 未发布` (Unreleased) in [`CHANGELOG.md`](CHANGELOG.md); a release stamps it with the version and publishes it as the Release notes
- **Release checks**: on main, clean tree, in sync with the remote; stops at the first unmet condition

<br>

<h1 id="docs">📄 Documentation</h1>

Design documents are in Chinese.

- [Requirements](docs/design/requirements.md): scope, input, what "seeing everything" means
- [Architecture](docs/design/architecture.md): artifacts and module boundaries, pipeline, frame rules, measurements
- [Benchmark design](docs/benchmark/design.md): method, conventions and decisions
- [Benchmark round 1](docs/benchmark/r1.md): full data for four clients and three tasks
- [Changelog](CHANGELOG.md) · [MIT License](LICENSE)
