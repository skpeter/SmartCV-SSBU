import configparser
import os
import subprocess
import sys
import textwrap
from pathlib import Path
from unittest.mock import patch

import pytest

from core.ensure_config import ensure_config, set_ini_value
from required_config import REQUIRED_CONFIG

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = (ROOT / "core" / "config.ini.example").read_text(encoding="utf-8")


class Answers:
    def __init__(self, *answers):
        self.answers = list(answers)
        self.prompts = []

    def __call__(self, prompt):
        self.prompts.append(prompt)
        if not self.answers:
            raise EOFError
        return self.answers.pop(0)


def write(tmp_path, mode="obs", source="", title="", done=False):
    text = EXAMPLE.replace("capture_mode = game", f"capture_mode = {mode}")
    text = text.replace("\nsource_title =", f"\nsource_title = {source}")
    text = text.replace("\nexecutable_title =", f"\nexecutable_title = {title}")
    if done:
        text = set_ini_value(text, "settings", "capture_setup_done", "true")
    path = tmp_path / "config.ini"
    path.write_bytes(text.encode("utf-8"))
    return path


def load(path):
    parser = configparser.RawConfigParser()
    parser.read(path, encoding="utf-8")
    return parser


def test_obs_first_run_asks_source_and_then_stays_silent(tmp_path):
    path = write(tmp_path)
    ask = Answers("", "  ", "Câmera 100% %(x)s")
    ensure_config(REQUIRED_CONFIG, path, ask)
    config = load(path)
    assert config["settings"]["capture_mode"] == "obs"
    assert config["obs"]["source_title"] == "Câmera 100% %(x)s"
    assert len(ask.prompts) == 3
    again = Answers()
    ensure_config(REQUIRED_CONFIG, path, again)
    assert again.prompts == []


def with_default_title(title):
    return [
        {**item, "default": title} if item["key"] == "executable_title" else item
        for item in REQUIRED_CONFIG
    ]


def test_existing_window_title_is_kept_without_asking(tmp_path):
    path = write(tmp_path, title="Custom")
    ask = Answers("2")
    ensure_config(with_default_title("Rivals2"), path, ask)
    config = load(path)
    assert config["settings"]["capture_mode"] == "game"
    assert config["settings"]["executable_title"] == "Custom"
    assert config["obs"]["source_title"] == ""
    assert len(ask.prompts) == 1


def test_empty_window_title_uses_the_default(tmp_path):
    path = write(tmp_path, mode="game")
    ask = Answers("")
    ensure_config(with_default_title("MARVEL T\u014dkon: Fighting Souls"), path, ask)
    assert load(path)["settings"]["executable_title"] == "MARVEL T\u014dkon: Fighting Souls"
    assert len(ask.prompts) == 1


def test_window_title_is_asked_when_there_is_no_default(tmp_path):
    path = write(tmp_path, mode="game")
    ensure_config(REQUIRED_CONFIG, path, Answers("", "Capture Viewer"))
    assert load(path)["settings"]["executable_title"] == "Capture Viewer"


def test_empty_source_is_asked_again_after_setup(tmp_path):
    path = write(tmp_path, done=True)
    ensure_config(REQUIRED_CONFIG, path, Answers("Switch"))
    assert load(path)["obs"]["source_title"] == "Switch"


def test_interrupted_setup_is_offered_again(tmp_path, capsys):
    path = write(tmp_path)
    with pytest.raises(SystemExit) as error:
        ensure_config(REQUIRED_CONFIG, path, Answers("1"))
    assert error.value.code == 1
    assert "[obs] source_title" in capsys.readouterr().out
    assert not load(path).has_option("settings", "capture_setup_done")


def test_no_console_keeps_a_complete_config(tmp_path):
    path = write(tmp_path, source="Switch")
    before = path.read_bytes()
    ensure_config(REQUIRED_CONFIG, path, Answers())
    assert path.read_bytes() == before


@pytest.mark.parametrize("mode", ["webcam", "OBS"])
def test_unknown_capture_mode_is_asked_again(tmp_path, mode):
    path = write(tmp_path, mode=mode, source="Switch", done=True)
    ensure_config(REQUIRED_CONFIG, path, Answers("1"))
    assert load(path)["settings"]["capture_mode"] == "obs"
    path = write(tmp_path, mode=mode, source="Switch", done=True)
    with pytest.raises(SystemExit):
        ensure_config(REQUIRED_CONFIG, path, Answers())


def test_header_with_trailing_text_is_not_duplicated(tmp_path):
    path = write(tmp_path)
    path.write_bytes(path.read_bytes().replace(b"[obs]", b"[obs] ; my source"))
    ensure_config(REQUIRED_CONFIG, path, Answers("1", "Switch"))
    assert load(path)["obs"]["source_title"] == "Switch"


@pytest.mark.parametrize("separator", ["\u0085", "\u2028"])
def test_unusual_line_separators_stay_inside_their_value(tmp_path, separator):
    path = write(tmp_path, source=f"A{separator}B")
    ensure_config(REQUIRED_CONFIG, path, Answers("1"))
    assert load(path)["obs"]["source_title"] == f"A{separator}B"


def test_escaped_percents_are_converted_once(tmp_path):
    path = write(tmp_path, source="Switch")
    path.write_bytes(path.read_bytes().replace(b"password =", b"password = a%%b"))
    ensure_config(REQUIRED_CONFIG, path, Answers("1"))
    assert load(path)["obs"]["password"] == "a%b"
    path.write_bytes(path.read_bytes().replace(b"a%b", b"a%%b"))
    ensure_config(REQUIRED_CONFIG, path, Answers())
    assert load(path)["obs"]["password"] == "a%%b"


def test_locked_config_still_starts_when_complete(tmp_path, capsys):
    path = write(tmp_path, source="Switch")
    with patch("core.ensure_config.os.replace", side_effect=PermissionError("locked")):
        ensure_config(REQUIRED_CONFIG, path, Answers("1"))
        assert "asked again" in capsys.readouterr().out
        with pytest.raises(SystemExit):
            ensure_config(REQUIRED_CONFIG, path, Answers("2", "Viewer"))
    assert load(path)["settings"]["capture_mode"] == "obs"
    assert [p.name for p in tmp_path.iterdir()] == ["config.ini"]


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_write_keeps_comments_and_newlines(newline):
    text = newline.join(EXAMPLE.splitlines()) + newline
    result = set_ini_value(text, "obs", "source_title", "Switch")
    before, after = text.split(newline), result.split(newline)
    assert len(before) == len(after)
    changed = [(a, b) for a, b in zip(before, after) if a != b]
    assert changed == [("source_title =", "source_title = Switch")]


def test_write_adds_missing_key_and_section():
    result = set_ini_value("[a]\nx = 1\n\n[b]\ny = 2\n", "a", "z", "3")
    assert result == "[a]\nx = 1\nz = 3\n\n[b]\ny = 2\n"
    assert set_ini_value("[a]\nx = 1\n", "c", "z", "3") == "[a]\nx = 1\n\n[c]\nz = 3\n"


def test_bom_is_removed(tmp_path):
    path = write(tmp_path, source="Switch", done=True)
    raw = path.read_bytes()
    path.write_bytes(b"\xef\xbb\xbf" + raw)
    ensure_config(REQUIRED_CONFIG, path, Answers())
    assert path.read_bytes() == raw


def test_missing_config_is_created_from_example(tmp_path):
    code = textwrap.dedent(f"""\
        import sys
        sys.path.insert(0, {str(ROOT)!r})
        from core.ensure_config import run_first_time_setup
        run_first_time_setup()
        """)
    done = subprocess.run(
        [sys.executable, "-c", code], cwd=tmp_path, input="1\nSwitch\n",
        capture_output=True, text=True, timeout=30, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    assert done.returncode == 0, done.stderr
    config = load(tmp_path / "config.ini")
    assert config["settings"]["capture_mode"] == "obs"
    assert config["obs"]["source_title"] == "Switch"
