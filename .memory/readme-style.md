---
name: readme-style
description: README 用书面语、官方口吻、名词性短语，HTML 排版，中英两份默认中文，emoji 克制，logo 小而居中
metadata:
  node_type: memory
  type: feedback
  originSessionId: 96eed699-5247-46ff-a0b0-750bd478f529
  modified: 2026-12-18T13:43:59.780Z
---

README 的写法（2026-12-18 定，排版参照用户的另一个项目 snug）：

- **语言**：
  - 书面语，简洁干练，官方口吻；
  - 标题、卖点、要点用名词性短语，如"逐秒全览 · 原画面回溯"，不写"vidoc 让 agent 看懂视频"这类主谓宾陈述句；
  - 能分点的分点；不用口语，如"靠猜""拿到""就够"。
- **排版**：
  - 用 HTML 排版；
  - 层次靠字号对比拉开（标题级别、粗体、`<sub>`），间距清楚。GitHub 会去掉 CSS，字号和颜色无法自定义。
- **双语**：`README.md` 为中文，默认显示；`README.en.md` 为英文；两份顶部互相切换。
- **头部**：
  - slogan 放在最上方，见 [[slogan]]；
  - logo 居中、尺寸小，不做成横幅。
- **emoji**：只用于点缀，例如每节标题一个；过量会显得幼稚、粗糙。
- **素材**：演示用的第三方影片可直接使用，注明原链接即可。

**Why:** 这是用户的审美要求；口语化的文字在 README 里显得不正式。

**How to apply:** 写 README 和其他对外文字时照此执行。给用户看的草稿同样用这种文风，不要先写成口语再改。
