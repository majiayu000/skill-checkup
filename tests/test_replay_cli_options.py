"""Replay honors shared CLI options on either side of the subcommand."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

from test_cli import make_home

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(("args", "expected"), [
    (["--no-claude", "--lang", "zh", "replay", "deploy-helper"], "窗口内真实触发 0 次"),
    (["replay", "deploy-helper", "--no-claude", "--lang", "zh"], "窗口内真实触发 0 次"),
    (["--lang", "zh", "replay", "deploy-helper", "--lang", "en"], "1 real requests triggered it"),
    (["--lang", "en", "replay", "deploy-helper", "--lang", "zh"], "窗口内真实触发 1 次"),
    (["replay", "deploy-helper"], "1 real requests triggered it"),
])
def test_replay_shared_options(tmp_path, args, expected):
    home = tmp_path / "home"
    make_home(home)
    env = {
        **os.environ,
        "HOME": str(home),
        "CLAUDE_CONFIG_DIR": str(home / ".claude"),
        "CODEX_HOME": str(home / ".codex"),
        "XDG_CACHE_HOME": str(tmp_path / "cache"),
        "XDG_CONFIG_HOME": str(tmp_path / "config"),
        "LC_ALL": "C",
        "PYTHONPATH": str(ROOT),
        "PYTHONUTF8": "1",
    }
    result = subprocess.run([sys.executable, "-m", "skill_checkup", *args],
                            cwd=home, env=env, capture_output=True, encoding="utf-8")
    assert result.returncode == 0, result.stderr
    assert expected in result.stdout
