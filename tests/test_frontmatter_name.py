import subprocess
import sys
from pathlib import Path

import pytest

from skill_checkup.inventory import Root, discover, parse_frontmatter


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
        (
            '---\n"name": receipt-sorter # upstream name\n' + DESCRIPTION + "metadata:\n  name: nested\n---\nBody\n",
            "receipt-sorter", None, (),
        ),
        (
            "---\n'name': 'other-name'\n" + DESCRIPTION + "---\nBody\n",
            "other-name", "fm_name_mismatch", ("does not match the folder", "与目录名"),
        ),
        (
            '---\n"name": old\nname: receipt-sorter\n' + DESCRIPTION + "---\nBody\n",
            "", "fm_duplicate_name", ("multiple top-level name keys", "多个顶层 name 键"),
        ),
        ("# Body only\n", "", "fm_missing", ("has no YAML frontmatter", "缺少 YAML frontmatter")),
        ("---\n" + DESCRIPTION, "", "fm_no_description", ("no description, so", "缺少 description")),
    ],
    ids=["absent", "quoted-empty", "quoted-blank", "declared-inline-delimiter", "mismatch", "quoted", "quoted-mismatch", "duplicate", "no-block", "unclosed"],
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


@pytest.mark.parametrize("field", [
    '"Name": receipt-sorter', '" name ": receipt-sorter', "'name-extra': receipt-sorter",
    'metadata:\n  "name": receipt-sorter', 'metadata: {\n"name": receipt-sorter\n}',
    "note: 'example\n\"name\": receipt-sorter\n  end'", '"name"\u00a0: receipt-sorter',
    '"name": "" # blank', '"name":receipt-sorter',
])
def test_quoted_name_requires_exact_top_level_declaration(tmp_path, field):
    folder = tmp_path / "receipt-sorter"
    folder.mkdir()
    (folder / "SKILL.md").write_text(f"---\n{field}\n{DESCRIPTION}---\nBody\n", encoding="utf-8")
    skill = discover([Root("synthetic", tmp_path, frozenset({"claude"}))])[folder.name]
    assert skill.problems == [("fm_no_name", {})]
    assert not skill.installs[0].declared_name


@pytest.mark.parametrize("first", ["name", "'name'", '"name"'])
@pytest.mark.parametrize("second", ["name", "'name'", '"name"'])
def test_duplicate_names_do_not_silently_pick_a_winner(tmp_path, first, second):
    folder = tmp_path / "receipt-sorter"
    folder.mkdir()
    text = f"---\n{first}: |-\n  original\n{DESCRIPTION}{second}: receipt-sorter\n---\nBody\n"
    (folder / "SKILL.md").write_text(text, encoding="utf-8")
    skill = discover([Root("synthetic", tmp_path, frozenset({"claude"}))])[folder.name]
    assert skill.problems == [("fm_duplicate_name", {})]
    assert "name" not in skill.frontmatter
    assert not skill.installs[0].declared_name
    assert skill.body == "Body\n"


def test_quoted_name_does_not_generalize_to_other_keys_or_nested_fields():
    fm, body = parse_frontmatter(
        '---\r\n"name" \t: |- # source\r\n  demo\r\nmetadata:\r\n  "name": nested\r\n'
        '"other": keep\r\n---\r\nBody\r\n'
    )
    assert fm == {"name": "demo", "metadata": "", '"other"': "keep"}
    assert body == "Body\r\n"


@pytest.mark.parametrize("prefix", [
    'metadata:\n  "first\nname: ghost\n  end"',
    "metadata: # comment\n\n  'first\nname: ghost\n  end'",
    'metadata:\n- "first\nname: ghost\n  end"',
    'metadata:\n  - "first\nname: ghost\n  end"',
    'metadata:\n  [ "first\nname: ghost\n  end" ]',
    'metadata:\n  { "key": "first\nname: ghost\n  end" }',
    'metadata:\n  "key": "first\nname: ghost\n  end"',
    'metadata:\n- one\n- "first\nname: ghost\n  end"',
    'metadata:\n  "quote: first\nname: ghost\n  end"',
    'metadata: &label\n  "first\nname: ghost\n  end"',
    'metadata:\n  &label "first\nname: ghost\n  end"',
    'metadata: !!str &label # comment\n  "first\nname: ghost\n  end"',
])
@pytest.mark.parametrize("duplicate", [False, True])
def test_name_like_text_inside_continued_value(tmp_path, prefix, duplicate):
    folder = tmp_path / "receipt-sorter"
    folder.mkdir()
    text = f'---\n"name": receipt-sorter\n{prefix}\n{DESCRIPTION}'
    if duplicate:
        text += "name: receipt-sorter\n"
    (folder / "SKILL.md").write_text(text + "---\nBody\n", encoding="utf-8")
    skill = discover([Root("synthetic", tmp_path, frozenset({"claude"}))])[folder.name]
    assert skill.problems == ([("fm_duplicate_name", {})] if duplicate else [])
    assert skill.installs[0].declared_name == ("" if duplicate else "receipt-sorter")


@pytest.mark.parametrize("prefix", [
    'metadata:\n-\n  "first\nname: ghost\n  end"',
    'metadata:\n  -\n    "first\nname: ghost\n    end"',
    'metadata:\n- # note\n\n  "first\nname: ghost\n  end"',
    'metadata:\n-\n  &node "first\nname: ghost\n  end"',
    'metadata:\n-\n  ["first\nname: ghost\n  end"]',
    'metadata:\n- - "first\nname: ghost\n  end"',
    'metadata:\n- -\n    "first\nname: ghost\n    end"',
    'metadata:\n- - &node ["first\nname: ghost\n    end"]',
    'metadata:\n- - - "first\nname: ghost\n  end"',
    'metadata:\n-',
    'metadata:\n- -',
    'metadata:\n- -x',
    'metadata:\n- plain [text',
    'metadata:\n- "literal name: ghost"',
])
@pytest.mark.parametrize("names,expected", [
    ('', "fm_no_name"),
    ('"name": receipt-sorter\n', None),
    ("'name': receipt-sorter\nname: receipt-sorter\n", "fm_duplicate_name"),
])
def test_name_diagnostics_after_sequence_nodes(tmp_path, prefix, names, expected):
    folder = tmp_path / "receipt-sorter"
    folder.mkdir()
    text = f"---\n{prefix}\n{names}{DESCRIPTION}---\nBody\n"
    (folder / "SKILL.md").write_text(text, encoding="utf-8")
    skill = discover([Root("synthetic", tmp_path, frozenset({"claude"}))])[folder.name]
    assert skill.problems == ([(expected, {})] if expected else [])
    assert skill.installs[0].declared_name == ("" if expected else "receipt-sorter")


@pytest.mark.parametrize("prefix", [
    'metadata:\n  &label\n  "first\nname: ghost\n  end"',
    "metadata:\n  &label\n  'first\nname: ghost\n  end'",
    'metadata:\n  !!str\n  "first\nname: ghost\n  end"',
    "metadata:\n  !!str\n  'first\nname: ghost\n  end'",
    'metadata:\n  &label !!str\n  "first\nname: ghost\n  end"',
    "metadata:\n  &label !!str\n  'first\nname: ghost\n  end'",
    'metadata:\n  &label # comment\n\n  ["first\nname: ghost\n  end"]',
    'metadata:\n-\n  &label\n  "first\nname: ghost\n  end"',
    'metadata:\n  &label\n  !!str\n  "first\nname: ghost\n  end"',
    'metadata:\n  &label',
    'metadata: &label',
    'metadata:\n- &label',
    'metadata:\n  &label\n  plain [text',
])
@pytest.mark.parametrize("names,expected", [
    ('', "fm_no_name"),
    ('"name": receipt-sorter\n', None),
    ("'name': receipt-sorter\nname: receipt-sorter\n", "fm_duplicate_name"),
])
def test_name_diagnostics_after_standalone_properties(tmp_path, prefix, names, expected):
    folder = tmp_path / "receipt-sorter"
    folder.mkdir()
    text = f"---\n{prefix}\n{names}{DESCRIPTION}---\nBody\n"
    (folder / "SKILL.md").write_text(text, encoding="utf-8")
    skill = discover([Root("synthetic", tmp_path, frozenset({"claude"}))])[folder.name]
    assert skill.problems == ([(expected, {})] if expected else [])
    assert skill.installs[0].declared_name == ("" if expected else "receipt-sorter")
