"""Check the public listing estimate with static, synthetic skills."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.fixture
def report_budget(tmp_path):
    home = tmp_path / "home"
    cwd = tmp_path / "project"
    cwd.mkdir()
    env = {
        **os.environ,
        "HOME": str(home),
        "XDG_CONFIG_HOME": str(tmp_path / "config"),
        "XDG_CACHE_HOME": str(tmp_path / "cache"),
        "CLAUDE_CONFIG_DIR": str(tmp_path / "claude-config"),
        "CODEX_HOME": str(tmp_path / "codex-config"),
        "PYTHONPATH": str(Path(__file__).resolve().parents[1]),
        "PYTHONIOENCODING": "utf-8",
    }

    def run(descriptions, chars, lang="en"):
        for name, description in descriptions.items():
            skill = home / ".claude" / "skills" / name
            skill.mkdir(parents=True)
            (skill / "SKILL.md").write_text(
                f"---\nname: {name}\ndescription: {description}\n---\n\nMetadata fixture.\n",
                encoding="utf-8",
            )
        out = tmp_path / "report.json"
        result = subprocess.run(
            [sys.executable, "-m", "skill_checkup", "--no-claude", "--no-codex",
             "--lang", lang, "--out", "-", "--json", str(out),
             "--listing-budget-chars", str(chars)],
            cwd=cwd, env=env, encoding="utf-8", capture_output=True, timeout=15,
        )
        assert result.returncode == 0, result.stderr
        assert not result.stderr
        data = json.loads(out.read_text(encoding="utf-8"))
        assert data["sessions"] == 0
        claude, codex = data["budget"]
        assert claude["runtime"] == "claude"
        assert codex["runtime"] == "codex" and codex["dropped"] == []
        return claude, result.stdout

    return run


@pytest.mark.parametrize(("lang", "residual"), [
    ("en", "skill names alone are 19 chars over budget"),
    ("zh", "仅 skill 名就超预算 19 字符"),
])
def test_never_counts_empty_text_as_dropped(report_budget, lang, residual):
    estimate, markdown = report_budget({"bare": "", "documented": "Note"}, 3, lang)
    assert estimate["total_chars"] == 26
    assert estimate["dropped"] == ["documented"]
    assert residual in markdown
    assert markdown.count(residual) == 2


def test_names_overflow_even_with_no_descriptions(report_budget):
    estimate, markdown = report_budget({"bare": "", "blank-skill": ""}, 1)
    assert estimate["total_chars"] == 23
    assert estimate["dropped"] == []
    assert "skill names alone are 22 chars over budget" in markdown
    assert "the skill list fits" not in markdown
    assert "Descriptions likely dropped" not in markdown


def test_names_fit_after_a_real_drop(report_budget):
    estimate, markdown = report_budget({"documented": "Note"}, 14)
    assert estimate["total_chars"] == 18
    assert estimate["dropped"] == ["documented"]
    assert "descriptions dropped: about 1" in markdown
    assert "skill names alone" not in markdown


def test_exact_fit_is_still_reported_without_drops(report_budget):
    estimate, markdown = report_budget({"documented": "Note"}, 18)
    assert estimate["total_chars"] == estimate["budget_chars"] == 18
    assert estimate["dropped"] == []
    assert "the skill list fits the listing budget" in markdown
    assert "skill names alone" not in markdown
