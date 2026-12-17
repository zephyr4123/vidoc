"""vidoc 的设置：默认值、开关和云端引擎的密钥，只从 ~/.vidoc/ 这一层取。

    ~/.vidoc/config.toml        默认值和开关，可以没有；没有的项用内置的
    ~/.vidoc/keys/<引擎>.env    云端引擎的密钥，一个引擎一个文件，只给本人读（600 或 400）

整个程序只有这一个来源：别处不读环境变量，也不读散在 ~/.config 等处的文件。设置在要用的命令开头
读一次；密钥在用到那个引擎时才读，读到的值只交给那个引擎，不进日志和错误信息。
"""

import re
import tomllib
from pathlib import Path

from pydantic import BaseModel, ConfigDict, ValidationError
from pydantic_core import ErrorDetails

from vidoc import workspace

# 设置文件里能写的，写在报错里
SHAPE = '[speech] engine = "whisper"、language = "zh"'


class ConfigError(Exception):
    """config.toml 写得不对：消息说明是哪一项、能写什么。"""


class KeyUnavailable(Exception):
    """密钥文件没有、别人能读、读不了或写法不对：消息说明怎么放，不带文件的内容。"""


class Speech(BaseModel):
    """转写的默认值：命令里没写 --engine、--language 时用。没设就用内置的引擎、由引擎自己认语言。"""

    model_config = ConfigDict(extra="forbid", frozen=True)

    engine: str | None = None
    language: str | None = None


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    speech: Speech = Speech()


def load(root: Path) -> Settings:
    """读 config.toml；没有这个文件就全用内置的。写错了停下，不猜、不跳过。"""
    path = workspace.config(root)
    try:
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return Settings()
    except OSError as e:
        raise ConfigError(f"读不了 {path}：{e.strerror}") from e
    except UnicodeDecodeError as e:
        raise ConfigError(f"{path} 不是 UTF-8 文本") from e
    try:
        return Settings.model_validate(tomllib.loads(text))
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"{path} 不是 TOML（{e}）；能写的：{SHAPE}") from e
    except ValidationError as e:
        wrong = "；".join(_problem(error) for error in e.errors())
        raise ConfigError(f"{path} 里 {wrong}；能写的：{SHAPE}") from e


def key(root: Path, name: str, variable: str, source: str) -> str:
    """name 引擎的密钥：keys/<name>.env 里 variable 那一行的值。source：去哪里申请，没有密钥时
    写在提示里。文件可以带整行注释、export 和引号，编辑器存成带 BOM 的也行。"""
    path = workspace.keys(root) / f"{name}.env"
    how = (
        f"一行 {variable}=…，chmod 600 {path}；vidoc 不从命令行读密钥（命令行参数别人用 ps 看得到）"
    )
    try:
        if not path.is_file():
            raise KeyUnavailable(
                f"没有 {name} 的密钥：{source}，写进 {path}"
                f"（目录不在就先 mkdir -m 700 -p {path.parent}；{how}）"
            )
        if path.stat().st_mode & 0o077:
            raise KeyUnavailable(f"{path} 组或其他人有权限，没有用它：chmod 600 {path}")
        text = path.read_text(encoding="utf-8-sig")
    except OSError as e:
        raise KeyUnavailable(f"读不了 {path}：{e.strerror}") from e
    except UnicodeDecodeError as e:
        raise KeyUnavailable(f"{path} 不是 UTF-8 文本（{how}）") from e
    for raw in text.splitlines():
        line = raw.strip().removeprefix("export ").strip()
        found, sep, value = line.partition("=")
        if sep and found.strip() == variable and (secret := value.strip().strip("\"'")):
            # 行尾注释、中文引号会混进密钥，发出去才被拒或在请求头里出错：在这里就说清
            if not re.fullmatch(r"[!-~]+", secret):
                raise KeyUnavailable(
                    f"{path} 里的密钥有空格或非 ASCII 字符（行尾注释？中文引号？）："
                    f"一行只写 {variable}=密钥"
                )
            return secret
    raise KeyUnavailable(f"{path} 里没有 {variable}（{how}）")


def _problem(error: ErrorDetails) -> str:
    """pydantic 的一条错误换成中文：哪一项，错在哪。"""
    where = ".".join(str(part) for part in error["loc"])
    if error["type"] == "extra_forbidden":
        return f"{where} 不认识"
    if error["type"] == "string_type":
        return f"{where} 要写成带引号的文字"
    if error["type"] == "model_type":
        return f"{where} 要写成一节（[{where}]）"
    return f"{where}：{error['msg']}"
