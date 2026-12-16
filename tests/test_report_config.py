"""Exercise optional config through the public CLI with synthetic metadata only."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.fixture
def report_with_config(tmp_path):
    home = tmp_path / "home"
    cwd = tmp_path / "project"
    cwd.mkdir()
    root = home / ".claude" / "skills"
    for name, body in {
        "healthy": "---\nname: healthy\ndescription: Sort notes\n---\n\nExamples.\n",
        "bare-note": "Metadata-free fixture.\n",
        "blank-note": "---\nname: blank-note\n---\n\nAnother fixture.\n",
    }.items():
        skill = root / name
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text(body, encoding="utf-8")
    config = tmp_path / "config" / "skill-checkup" / "config.json"
    config.parent.mkdir(parents=True)
    out = tmp_path / "report.json"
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

    def run(value, *, missing=False):
        if not missing:
            config.write_text(json.dumps(value), encoding="utf-8")
        out.unlink(missing_ok=True)
        result = subprocess.run(
            [sys.executable, "-m", "skill_checkup", "--no-claude", "--no-codex",
             "--lang", "en", "--out", "-", "--json", str(out)],
            cwd=cwd, env=env, encoding="utf-8", capture_output=True, timeout=15,
        )
        assert result.returncode == 0, result.stderr
        assert not result.stderr
        data = json.loads(out.read_text(encoding="utf-8"))
        assert data["sessions"] == 0
        return data["findings"], result.stdout

    return root, run


@pytest.mark.parametrize("value", [None, [], True, "old config"])
def test_nonobject_top_level_uses_defaults(report_with_config, value):
    _, run = report_with_config
    baseline, _ = run(None, missing=True)
    found, _ = run(value)
    assert found == baseline


@pytest.mark.parametrize("value", [None, 7, {"not": "a list"}, "~/.old-skill-registry"])
def test_invalid_root_setting_keeps_valid_known_issue(report_with_config, value):
    _, run = report_with_config
    found, markdown = run({
        "deprecated_roots": value,
        "known_issues": {"frontmatter": {"bare-note": "Accepted fixture"}},
    })
    assert [(f["skill"], f["kind"]) for f in found] == [
        ("bare-note", "known"), ("blank-note", "frontmatter"),
    ]
    assert "(Accepted fixture)" in markdown


def test_invalid_known_issue_group_keeps_other_findings(report_with_config):
    root, run = report_with_config
    found, markdown = run({
        "deprecated_roots": [None, str(root / "healthy")],
        "known_issues": {
            "frontmatter": [],
            "deprecated-root": {"healthy": "Slated for a tidy-up"},
        },
    })
    assert [(f["skill"], f["kind"]) for f in found] == [
        ("bare-note", "frontmatter"), ("blank-note", "frontmatter"), ("healthy", "known"),
    ]
    assert "(Slated for a tidy-up)" in markdown


def test_only_string_reasons_accept_findings(report_with_config):
    _, run = report_with_config
    found, markdown = run({
        "known_issues": {"frontmatter": {"bare-note": {"reason": "not a string"},
                                        "blank-note": "Valid sibling"}},
    })
    assert [(f["skill"], f["kind"]) for f in found] == [
        ("bare-note", "frontmatter"), ("blank-note", "known"),
    ]
    assert "(Valid sibling)" in markdown
    assert "not a string" not in markdown


def test_well_formed_config_still_marks_known_and_deprecated(report_with_config):
    root, run = report_with_config
    found, markdown = run({
        "deprecated_roots": [str(root / "healthy")],
        "known_issues": {"frontmatter": {"bare-note": "Accepted fixture"}},
    })
    assert {(f["skill"], f["kind"]) for f in found} == {
        ("bare-note", "known"), ("blank-note", "frontmatter"), ("healthy", "deprecated-root"),
    }
    assert "(Accepted fixture)" in markdown
