"""画面编号：分钟 → 秒 → 断点三层归属，图、文件、任务、笔记全程用同一套编号。"""


def second_id(second: int) -> str:
    """秒的编号：`0:05` 指 [0:05, 0:06) 这一秒；满一小时写成 `h:mm:ss`。"""
    if second < 0:
        raise ValueError(f"秒数不能为负：{second}")
    hours, rest = divmod(second, 3600)
    minutes, seconds = divmod(rest, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{seconds:02d}"
    return f"{minutes}:{seconds:02d}"


def break_id(second: int, n: int) -> str:
    """断点的编号：所属秒的编号加从 1 起的序号，看到编号就知道归属哪一秒。"""
    if n < 1:
        raise ValueError(f"断点序号从 1 开始：{n}")
    return f"{second_id(second)}-{n}"
