"""地图的输出：作业目录最上层的 `README.md`，AI 看这个视频从这里开始。

它只是 `.state/` 里契约的可读版：按分钟列出主线图、有补充图的秒、人声在哪，不另存一份事实。
人声的文字一分钟一份，放在 `speech/` 里，地图每分钟一行指过去。
"""

FILE = "README.md"
SPEECH_DIR = "speech"


def speech_file(minute: int) -> str:
    """`speech/m0000.md` 是第 0 分钟的人声，和主线图 `main/m0000-p*.jpg` 同一个分钟编号。"""
    return f"{SPEECH_DIR}/m{minute:04d}.md"
