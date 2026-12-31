"""Quoted whitespace should not hide a missing skill description."""
from pathlib import Path
import subprocess
import sys

import pytest

from skill_checkup.inventory import Root, discover


@pytest.mark.parametrize(
    "value,expected,problem",
    [
        ("'   ' # placeholder", "   ", "fm_no_description"),
        ('"\u3000"', "\u3000", "fm_no_description"),
        ("''", "", "fm_no_description"),
        ("'  Sort receipts  '", "  Sort receipts  ", None),
        ('"# invoices"', "# invoices", None),
    ],
)
def test_description_lint_preserves_declared_value(tmp_path, value, expected, problem):
    root = tmp_path / ".claude" / "skills"
    folder = root / "receipts"
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text(
        f"---\nname: receipts\ndescription: {value}\n---\nBody\n", encoding="utf-8"
    )
    env = {
        "HOME": str(tmp_path),
        "XDG_CACHE_HOME": str(tmp_path / "cache"),
        "XDG_CONFIG_HOME": str(tmp_path / "config"),
        "PYTHONPATH": str(Path(__file__).resolve().parents[1]),
    }
    for lang, diagnostic in (("en", "no description, so"), ("zh", "缺少 description")):
        result = subprocess.run(
            [sys.executable, "-m", "skill_checkup", "--lang", lang, "--out", "-",
             "--no-claude", "--no-codex"],
            cwd=tmp_path, env=env, capture_output=True, encoding="utf-8", check=True,
        )
        assert "`receipts`" in result.stdout
        assert result.stdout.count(diagnostic) == int(problem is not None)

    skill = discover([Root("synthetic", root, frozenset({"claude"}))])["receipts"]
    assert skill.description == skill.installs[0].description == expected
    assert [code for code, _ in skill.problems] == ([problem] if problem else [])
