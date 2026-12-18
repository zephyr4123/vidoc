# 更新日志

版本号遵循[语义化版本](https://semver.org/lang/zh-CN/)。每一节即对应 GitHub Release 的说明。改动随手记入「## 未发布」一节，发版时由 `vidoc dev release X.Y.Z` 定为该版本，流程见 [README · 开发](README.md#development)。

## 1.1.1 · 2026-12-18

- **`vidoc rm` 接受原视频路径**：与 info、frame、browse 一致，按内容指纹找到产物；改名、移动后同样认得。`vidoc list` 中的名字照常可用。

## 1.1.0 · 2026-12-18

- **开发命令** `vidoc dev`：
  - `dev check`：全部门禁（测试、lint、格式、类型、依赖规则）；`--whisper` 附带真模型转写测试；
  - `dev release X.Y.Z`：发版，Release 说明取本节；取代 `scripts/release.sh`。

## 1.0.0 · 2026-12-18

首个正式版本。

- **命令**：
  - 视频处理：`info`、`browse`、`frame`、`audio`、`speech`、`replay`；
  - 归档管理：`list`、`rm`、`clean`；
  - 安装管理：`install`、`update`、`uninstall`、`skill`；
  - `--version` 查看版本。
- **逐秒浏览**：每秒一格的主线图，画面变化处另出补充图。新增信息以 x264 重编码字节数计量，断点预算可调。
- **原画面**：单帧、连续帧（每张至多 30 帧）、局部裁切、整片全貌。
- **声音**：
  - 对齐时间轴的音轨；每分钟一张声音图和一张逐秒表，含响度、频段、起音、节拍候选；
  - 可放大指定区间、标注拍网格；
  - 支持音频文件。
- **转写**：本地 whisper 与云端豆包两种引擎，逐句附起止时间；可单独转写指定区间。
- **产物**：一视频一目录，统一位于 `~/.vidoc/videos/`。按内容识别视频，输入、参数与代码均未变化的步骤自动跳过。
- **Agent 接入**：全局 skill，含由粗及细的读法，以及学习参考片手法再做新片的套餐（`remake.md`）。
- **横评**：四家客户端、三道题的第一轮结果，见 [docs/benchmark/r1.md](docs/benchmark/r1.md)。
