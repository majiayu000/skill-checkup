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


@pytest.mark.parametrize("value", [
    "Use when: mail", "邮件:\t收件箱", "Trigger:", "Use when: # note",
    "Use#tag: mail", "Use when: one: two",
])
def test_plain_description_mapping_separator(tmp_path, value):
    folder = tmp_path / "demo"
    folder.mkdir()
    (folder / "SKILL.md").write_bytes(
        f"---\r\nname: demo\r\ndescription: {value}\r\n---\r\nBody\r\n".encode()
    )
    skill = discover([Root("synthetic", tmp_path, frozenset({"claude"}))])["demo"]
    assert skill.problems == [("fm_description_colon", {})]
    assert skill.body == "Body\n"
    assert skill.body_line_offset == 4


@pytest.mark.parametrize("value", [
    '"Use when: mail" # note: here', "'Don''t: panic'", "Use when:mail",
    "Use when # example: mail", "Use when\t# example: mail", "Time 09:30",
    "Visit https://example.org:8080", "Use when： mail", "Use when:\u00a0mail",
    "Use when:\u3000mail", "Use when:\u00a0", "Use when:\u3000 # note",
    "|-\n  Use when: mail", "> # note: here\n  Use when: mail",
    '!!str "Use when: mail"', '&label "Use when: mail"',
])
def test_description_colon_controls(tmp_path, value):
    folder = tmp_path / "demo"
    folder.mkdir()
    (folder / "SKILL.md").write_text(
        f"---\nname: demo\ndescription: {value}\nmetadata:\n  description: nested: text\n"
        "---\ndescription: body: text\n", encoding="utf-8"
    )
    skill = discover([Root("synthetic", tmp_path, frozenset({"claude"}))])["demo"]
    assert not skill.problems


@pytest.mark.parametrize("lang,detail,fix", [
    ("en", "unquoted description", "Quote the entire value"),
    ("zh", "未加引号的 description", "用引号包裹整个值"),
])
def test_description_colon_report(tmp_path, lang, detail, fix):
    folder = tmp_path / ".claude" / "skills" / "demo"
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text(
        "---\nname: demo\ndescription: Use when: mail\n---\nBody\n", encoding="utf-8"
    )
    result = subprocess.run(
        [sys.executable, "-m", "skill_checkup", "--lang", lang, "--out", "-",
         "--no-claude", "--no-codex"],
        cwd=tmp_path, capture_output=True, encoding="utf-8", check=True,
        env={"HOME": str(tmp_path), "PYTHONPATH": str(Path(__file__).resolve().parents[1])},
    )
    assert detail in result.stdout
    assert fix in result.stdout
    assert 'description: "Use when: mail"' in result.stdout


@pytest.mark.parametrize("head", [
    'description: "First line\ndescription: nested: text\n  ending"',
    'description: good\nother: "First line\ndescription: nested: text\n  ending"',
    'description: good\nother: ["First line\ndescription: nested: text\n  ending"]',
    "description: good\nother: 'Don''t\ndescription: nested: text\n  panic'",
    'description: good\nother: [one,\n  {"key": "say \\"hello\\"\ndescription: nested: text\n  ending"}]',
])
def test_description_like_text_in_quoted_continuation(tmp_path, head):
    folder = tmp_path / "demo"
    folder.mkdir()
    (folder / "SKILL.md").write_text(
        f"---\nname: demo\n{head}\n---\nBody\n", encoding="utf-8"
    )
    skill = discover([Root("synthetic", tmp_path, frozenset({"claude"}))])["demo"]
    assert not skill.problems


@pytest.mark.parametrize("prefix", [
    'other: "first\n  ending" # "',
    "other: [one, 'don''t\n  panic']",
    'other: Don\'t quote "this',
    'other: |\n  sample: "not a quote',
    'other: plain [text # "',
])
def test_bad_description_after_other_field(tmp_path, prefix):
    folder = tmp_path / "demo"
    folder.mkdir()
    (folder / "SKILL.md").write_text(
        f"---\nname: demo\n{prefix}\ndescription: bad: plain\n---\nBody\n", encoding="utf-8"
    )
    skill = discover([Root("synthetic", tmp_path, frozenset({"claude"}))])["demo"]
    assert skill.problems == [("fm_description_colon", {})]
