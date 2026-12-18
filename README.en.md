<div align="center">

[简体中文](README.md) · **English**

<br>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/logo-dark.svg">
  <img src="docs/assets/logo.svg" width="112" alt="vidoc">
</picture>

# vidoc

<h3>Make Video the Agents' Domain, Once Again.</h3>

Video understanding infrastructure for any agent<br>Per-second sheets · Source frames on demand · Sound charts · Transcripts · One directory per video

[![Release](https://img.shields.io/badge/release-v1.0.0-blue)](https://github.com/zephyr4123/vidoc/releases/latest) ![Platform macOS](https://img.shields.io/badge/platform-macOS-black?logo=apple) ![Python 3.13 auto-installed](https://img.shields.io/badge/Python-3.13%20%C2%B7%20auto--installed-3776AB?logo=python&logoColor=white) ![Any agent](https://img.shields.io/badge/agents-any-success) ![No video model required](https://img.shields.io/badge/video%20model-not%20required-orange) [![License MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

[Positioning](#positioning) · [Benchmark](#benchmark) · [Quick start](#quick-start) · [Commands](#commands) · [Artifacts](#artifacts) · [Principles](#principles) · [Development](#development)

<br>

<img src="docs/assets/hero.en.png" width="92%" alt="A 16-second video processed by vidoc: per-second sheets, consecutive frames and sound charts, stored in one directory">

<p><sub>Sample footage: Douyin template "权威四分屏淘汰入场卡点模板" (<a href="https://www.douyin.com/video/7714743414205485939">source</a>)</sub></p>

</div>

<br>

<h1 id="positioning">🧭 Positioning</h1>

Agents such as Claude Code can already understand video: extract frames with FFmpeg, tile them, read them image by image. The issue is not capability, but three gaps:

| Today | vidoc |
| :--- | :--- |
| **No direction**: no clear starting point; sampling varies from run to run | **Coarse to fine**: browse the whole video second by second, locate the second, then pull the source frames |
| **Uniform sampling**: details and brief changes slip through; conclusions rest on guesswork | **Change-driven sampling**: new information measured frame by frame; more frames kept where the picture changes |
| **Scattered artifacts**: scripts and frames spread across directories; hard to reuse or clean up | **Kept together**: one directory per video, easy to view, reuse and remove |

> Writing code is already an agent's instinct. vidoc aims to make video understanding one as well — install and use.

### Features

- **Not tied to any agent**: a command-line tool plus one skill; any agent that can run commands and read images can use it, such as Claude Code, Codex and Antigravity. No video multimodal model required
- **No fixed pipeline**: instead of a preset pipeline, a set of commands with clear responsibilities that the agent selects and combines per question. Long videos: browse second by second, then locate segment by segment; effect shots: pull consecutive frames directly; music: read the sound charts directly
- **Any kind of video**: complex editing templates, fast-cut edits, long documentaries, lecture recordings and everyday phone footage, all handled by the same commands
- **Traceable**: every image and every cell maps back to the source video by index and timestamp; agents remain free to extract frames on their own

<br>

<h1 id="benchmark">📊 Benchmark</h1>

Same task, same agent, one run with vidoc and one without. Below: every tool call made by Claude Code + Opus 5.5 while breaking down a 16-second editing template.

<p align="center"><img src="docs/assets/trajectory.en.svg" width="100%" alt="Tool-call timeline: 33 self-built steps without vidoc, 6 with vidoc, answered 114 seconds earlier"></p>

<p><sub>Self-built steps: Bash calls outside vidoc — running FFmpeg, writing scripts, arranging files</sub></p>

**Claude Code + Opus 5.5 · two fast-cut editing clips**

| Metric | Four-split beat sync (0:16) | Mask beat sync (0:11) |
| :--- | :--- | :--- |
| Time | 523 → 409 s (−22%) | 586 → 362 s (−38%) |
| Self-built steps | 33 → 6 | 31 → 3 |
| Cache-read tokens | 2.56M → 1.88M (−27%) | 3.59M → 1.65M (−54%) |
| Tool errors | 1 → 0 | 1 → 0 |
| New files | 891 scattered in the run directory → 88 in `~/.vidoc` | 347 scattered in `/tmp` → 86 in `~/.vidoc` |

- **Codex + gpt-6.3-astra**: faster on all three tasks: −9%, −23%, −7%
- **Full data**: four clients, three tasks, including results where vidoc did not help — see the [benchmark report](docs/benchmark/r1.md) (in Chinese)

<br>

<h1 id="quick-start">🚀 Quick start</h1>

**1. Install**

```bash
git clone https://github.com/zephyr4123/vidoc.git && cd vidoc
sh install.sh
```

Open a new terminal and the global `vidoc` command is ready. No Python or uv needed beforehand; the program, dependencies, models, keys and all artifacts live in `~/.vidoc/`.

**2. Connect an agent**

Send this to your agent (Claude Code, Codex, Antigravity, etc.):

> Run `vidoc skill` and follow its instructions to install vidoc as a global skill.

**3. Ask**

Ask about any local video or audio file, for example:

> Break down the editing of `~/Downloads/ref.mp4` in detail, matching every cut to the beat.

- **Update**: `vidoc update` reinstalls from the source directory used at install time
- **Uninstall**: `vidoc uninstall --yes` removes all of `~/.vidoc/` (keys included), the PATH entry and the skill links

<br>

<h1 id="commands">🧰 Commands</h1>

| Command | Purpose | Output |
| :--- | :--- | :--- |
| `vidoc info` | Basics: duration, picture, codecs, audio tracks, embedded subtitles | Map `README.md` |
| `vidoc browse` | Per-second browsing: one cell per second, extra sheets where the picture changes | `main/` · `extra/` |
| `vidoc frame` | Source frames: single frames, consecutive frames, crops, whole-video overview | `detail/` |
| `vidoc audio` | Sound charts: loudness, bands, onsets, tempo candidates | `audio/` |
| `vidoc speech` | Transcription: local whisper or cloud Doubao, one timed sentence per line | `speech/` |
| `vidoc replay` | Verification: rebuild what the agent sees into a video, side by side with the original | `replay/` |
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
vidoc rm <name>
vidoc clean --yes
```

- **Doubao key**: `~/.vidoc/keys/doubao.env`, one line `VOLC_SPEECH_API_KEY=…`, mode 600; requires the Recorded-Audio Recognition 2.0 service in the Doubao Speech console (Volcengine Ark keys do not work)
- **Default engine and language**: set `engine` and `language` under `[speech]` in `~/.vidoc/config.toml`
- **Input**: any local video FFmpeg can decode (MP4, MOV, MKV, WebM, AVI, GIF, …) and audio (MP3, WAV, M4A, FLAC, …); audio files support `info`, `audio` and `speech`; download online videos first

</details>

<br>

<h1 id="artifacts">🗂 Artifacts</h1>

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

- **One timeline**: picture, sound and transcript share one origin and one time notation; any time printed on any artifact goes straight into `vidoc frame`
- **Incremental reuse**: videos are recognized by content, even after renaming; steps whose input, parameters and code are unchanged are skipped
- **Reading guide**: the global skill (`~/.vidoc/skill/SKILL.md`); every map points to it on its first line

<br>

<h1 id="principles">⚙️ Principles</h1>

<details>
<summary>Change-driven sampling</summary>

- **Measuring information**: each frame's thumbnail is re-encoded with x264; the byte count is the new information. Scrolling, panning and flashbacks to earlier shots cost almost nothing; only new content counts
- **Breakpoint budget**: once the new information within a second reaches the budget, another breakpoint frame is kept, so the unseen new information between two kept frames always stays below the budget
- **Division of labor**: thumbnails are 200 px wide per cell, enough for the storyline and large text such as titles and buttons; details go back to the source frame via `vidoc frame`
- **Cost**: main sheets take about 6,100 tokens per minute for portrait video and about 2,150 for landscape

</details>

<br>

<h1 id="development">🔧 Development</h1>

Development, testing and releasing are commands as well, run from the source directory:

| Command | Purpose |
| :--- | :--- |
| `uv run vidoc …` | Run the current code |
| `vidoc dev check` | Every gate: tests, lint, formatting, types, dependency rules |
| `vidoc dev check --whisper` | Plus the real-model transcription test |
| `vidoc dev release X.Y.Z` | Release: stamp the changelog, bump the version, run the gates, commit, tag, push, create the Release |
| `vidoc update` | Bring the global command up to the current source |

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
