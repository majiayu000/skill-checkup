import subprocess
import sys
from pathlib import Path

import pytest

from skill_checkup.inventory import Root, discover


DESCRIPTION = "description: Sort receipts --- keep original dates\n"
EN = "frontmatter must declare a non-empty name"
ZH = "frontmatter 必须声明非空的 name"


@pytest.mark.parametrize(
    "text, declared, problem, fragments",
    [
        ("---\n" + DESCRIPTION + "---\nBody\n", "", "fm_no_name", (EN, ZH)),
        ('---\nname: ""\n' + DESCRIPTION + "---\nBody\n", "", "fm_no_name", (EN, ZH)),
        ("---\nname: '   '\n" + DESCRIPTION + "---\nBody\n", "   ", "fm_no_name", (EN, ZH)),
        ("---\nname: receipt-sorter\n" + DESCRIPTION + "---\nBody\n", "receipt-sorter", None, ()),
        (
            "---\nname: other-name\n" + DESCRIPTION + "---\nBody\n",
            "other-name",
            "fm_name_mismatch",
            ("does not match the folder", "与目录名"),
        ),
        ("# Body only\n", "", "fm_missing", ("has no YAML frontmatter", "缺少 YAML frontmatter")),
        ("---\n" + DESCRIPTION, "", "fm_no_description", ("no description, so", "缺少 description")),
    ],
    ids=["absent", "quoted-empty", "quoted-blank", "declared-inline-delimiter", "mismatch", "no-block", "unclosed"],
)
def test_report_preserves_folder_identity_and_lints_declared_name(tmp_path, text, declared, problem, fragments):
    home = tmp_path / "home"
    skills_root = home / ".claude" / "skills"
    skill_dir = skills_root / "receipt-sorter"
    skill_dir.mkdir(parents=True)
    skill_md = skill_dir / "SKILL.md"
    skill_md.write_text(text, encoding="utf-8")
    env = {
        "HOME": str(home),
        "XDG_CACHE_HOME": str(tmp_path / "cache"),
        "XDG_CONFIG_HOME": str(tmp_path / "config"),
        "PYTHONPATH": str(Path(__file__).resolve().parents[1]),
    }
    for lang, missing_message in (("en", EN), ("zh", ZH)):
        completed = subprocess.run(
            [sys.executable, "-m", "skill_checkup", "--lang", lang, "--out", "-",
             "--no-claude", "--no-codex"],
            cwd=home, env=env, capture_output=True, text=True, encoding="utf-8", check=True,
        )
        report = completed.stdout
        assert "`receipt-sorter`" in report
        if not fragments:
            assert missing_message not in report
        else:
            fragment = fragments[0 if lang == "en" else 1]
            assert report.count(fragment) == 1
            if problem != "fm_no_name":
                assert missing_message not in report

    skills = discover([Root("synthetic", skills_root, frozenset({"claude"}))])
    assert list(skills) == ["receipt-sorter"]
    skill = skills["receipt-sorter"]
    assert skill.name == "receipt-sorter"
    assert skill.skill_md == skill_md
    assert len(skill.installs) == 1
    assert skill.installs[0].declared_name == declared
    assert skill.installs[0].runtimes == frozenset({"claude"})
    assert [code for code, _ in skill.problems] == ([problem] if problem else [])
