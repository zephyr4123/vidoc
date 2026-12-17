"""设置层：config.toml 里的默认值、keys/ 里的密钥，整个程序只从这里取。"""

from pathlib import Path

import pytest

from tests.conftest import put_key
from vidoc import config

KEY = "test-key-123"
VARIABLE = "VOLC_SPEECH_API_KEY"
SOURCE = "在豆包语音控制台建一个 API Key"


def _key(root: Path) -> str:
    return config.key(root, "doubao", VARIABLE, SOURCE)


def _write(root: Path, text: str) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    path = root / "config.toml"
    path.write_text(text, encoding="utf-8")
    return path


def test_without_a_settings_file_everything_is_built_in(tmp_path: Path) -> None:
    assert config.load(tmp_path) == config.Settings()
    assert config.load(tmp_path).speech.engine is None


def test_defaults_are_read_from_the_settings_file(tmp_path: Path) -> None:
    _write(tmp_path, '# 我的默认\n[speech]\nengine = "doubao"\nlanguage = "ko"\n')
    speech = config.load(tmp_path).speech
    assert (speech.engine, speech.language) == ("doubao", "ko")


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ('[speech]\nengin = "doubao"\n', "speech.engin 不认识"),
        ('[speach]\nengine = "doubao"\n', "speach 不认识"),
        ("[speech]\nengine = 1\n", "speech.engine 要写成带引号的文字"),
        ('speech = "doubao"\n', "speech 要写成一节"),
        ("[speech\n", "不是 TOML"),
    ],
)
def test_a_settings_file_written_wrong_stops_and_says_where(
    tmp_path: Path, text: str, said: str
) -> None:
    """拼错的一项不会被悄悄跳过：停下说清是哪一项、能写什么。"""
    path = _write(tmp_path, text)
    with pytest.raises(config.ConfigError) as stop:
        config.load(tmp_path)
    message = str(stop.value)
    assert said in message and str(path) in message and "能写的" in message


def test_the_key_is_read_from_its_own_file_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """环境变量里有也不用：没有文件就说清放到哪、怎么放。"""
    monkeypatch.setenv(VARIABLE, KEY)
    with pytest.raises(config.KeyUnavailable) as stop:
        _key(tmp_path)
    message = str(stop.value)
    path = tmp_path / "keys" / "doubao.env"
    assert str(path) in message and SOURCE in message
    assert f"{VARIABLE}=" in message and "600" in message
    put_key(tmp_path / "keys")
    assert _key(tmp_path) == KEY


def test_a_key_others_can_read_is_not_used(tmp_path: Path) -> None:
    path = put_key(tmp_path / "keys", mode=0o644)
    with pytest.raises(config.KeyUnavailable, match=f"chmod 600 {path}"):
        _key(tmp_path)


def test_a_key_file_written_like_a_shell_env_file_is_read(tmp_path: Path) -> None:
    """用户原来的密钥文件（带整行注释、export、引号，编辑器存成带 BOM 的也行）原样挪进来就能用。"""
    put_key(tmp_path / "keys", text=f'\ufeff# 豆包语音\nexport {VARIABLE}="quoted-key"\n')
    assert _key(tmp_path) == "quoted-key"


@pytest.mark.parametrize("line", [f"{VARIABLE}=secret-1 # 豆包", f"{VARIABLE}=“secret-1”"])
def test_a_key_with_spaces_or_odd_characters_stops_without_echoing_it(
    tmp_path: Path, line: str
) -> None:
    """行尾注释、中文引号会混进密钥：用之前就停下说清，提示里不带密钥。"""
    put_key(tmp_path / "keys", text=line + "\n")
    with pytest.raises(config.KeyUnavailable, match="行尾注释") as stop:
        _key(tmp_path)
    assert "secret-1" not in str(stop.value)


@pytest.mark.parametrize("trouble", ["unreadable", "not-utf8"])
def test_a_key_file_that_cannot_be_read_says_which_file(tmp_path: Path, trouble: str) -> None:
    path = put_key(tmp_path / "keys")
    if trouble == "unreadable":
        path.chmod(0o000)
    else:
        path.write_bytes(f"{VARIABLE}=\xff\xfe\n".encode("latin-1"))
    try:
        with pytest.raises(config.KeyUnavailable, match=str(path)):
            _key(tmp_path)
    finally:
        path.chmod(0o600)


def test_a_key_file_without_the_key_says_so(tmp_path: Path) -> None:
    put_key(tmp_path / "keys", text="OTHER=1\n")
    with pytest.raises(config.KeyUnavailable, match=VARIABLE):
        _key(tmp_path)
