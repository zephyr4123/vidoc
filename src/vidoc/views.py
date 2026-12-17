"""按需取的图（vidoc frame 的细节、vidoc audio 的放大）怎么复用：文件名就是规范化后的请求，名字和
版本都一致就直接返回，不再解码、不再画；版本不一致就原地覆盖。不做自动清理。

版本由 pipeline 定：vidoc 的源码指纹，加上这张图依据的输入（如放大叠着的转写）的指纹。每张图的
版本另记一个小文件，放在 `.state/views/` 下，路径和图的相对路径一样。
"""

from dataclasses import dataclass
from pathlib import Path

DIR = ".state/views"


@dataclass(frozen=True)
class Views:
    """一条命令里按需取的图：workdir 是视频目录，version 是这一次的版本。"""

    workdir: Path
    version: str

    def current(self, file: str) -> bool:
        """file（相对视频目录）在、而且是这个版本画的。"""
        stamp = self._stamp(file)
        return (
            (self.workdir / file).exists()
            and stamp.exists()
            and stamp.read_text(encoding="utf-8") == self.version
        )

    def redraw(self, file: str) -> None:
        """要重画 file：先作废旧的版本记录，画到一半中断时下次必然重画。"""
        self._stamp(file).unlink(missing_ok=True)

    def done(self, file: str) -> None:
        stamp = self._stamp(file)
        stamp.parent.mkdir(parents=True, exist_ok=True)
        stamp.write_text(self.version, encoding="utf-8")

    def _stamp(self, file: str) -> Path:
        return self.workdir / DIR / f"{file}.version"
