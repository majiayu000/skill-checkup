"""Grouped Codex skill directories, using synthetic installations only."""

import json

import pytest

from skill_checkup import broken, inventory
from skill_checkup.__main__ import main


def install(folder, body="Proofread the draft."):
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text(
        f"---\nname: {folder.name}\ndescription: Proofread a document.\n---\n{body}",
        encoding="utf-8",
    )
    return folder


@pytest.mark.parametrize("location", ["home/.agents", "home/.codex", "project/.agents"])
@pytest.mark.parametrize("lang", ["en", "zh"])
def test_grouped_cli(tmp_path, monkeypatch, location, lang):
    home, project = tmp_path / "home", tmp_path / "project"
    home.mkdir()
    project.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / "config"))
    monkeypatch.chdir(project)
    root = tmp_path / location / "skills"
    (install(root / "desk/alpha", "Read scripts/missing.py") / "scripts").mkdir()
    install(root / "desk/tools/beta")

    assert main(["--no-claude", "--no-codex", "--lang", lang, "--json", "report.json"]) == 0
    data = json.loads((project / "report.json").read_text())
    assert data["skills"] == 2 and not data["sessions"]
    assert [(f["skill"], f["kind"]) for f in data["findings"]] == [("alpha", "dead-path")]
    report = (project / "skill-checkup-report.md").read_text()
    assert "`alpha`" in report and "scripts/missing.py" in report


def scan(root):
    roots = [inventory.Root("agents", root, frozenset({"codex"}))]
    skills = inventory.discover(roots)
    return skills, {(f.skill, f.code) for f in broken.check(skills, roots)}


def test_depth_hidden_and_assets(tmp_path):
    root = tmp_path / "skills"
    six = install(root / "a/b/c/d/e/six")
    install(six / "seven")
    install(root / "a/b/c/d/e/f/also-seven")
    install(root / ".hidden/secret")
    install(root / "a/.hidden/private")
    (install(root / "basic") / "scripts").mkdir()
    skills, findings = scan(root)
    assert set(skills) == {"six", "basic"}
    assert not any(name in {"a", "basic", "scripts"} for name, _ in findings)


def test_broken_siblings_are_not_hidden(tmp_path):
    root = tmp_path / "skills"
    install(root / "desk/alpha")
    (root / "desk/empty").mkdir()
    (root / "desk/bad/SKILL.md").mkdir(parents=True)
    (root / "desk/link").symlink_to("gone")
    (root / "unfinished").mkdir()
    assert scan(root)[1] == {
        ("desk/empty", "no_skill_md"), ("desk/bad", "no_skill_md"),
        ("desk/link", "dangling_link"), ("unfinished", "no_skill_md"),
    }


def test_group_links_aliases_and_cycles(tmp_path):
    root = tmp_path / "skills"
    leaf = install(root / ".source/alpha")
    (root / "desk").symlink_to(".source")
    (root / "other").symlink_to(".source")
    (root / "desk/back").symlink_to(root)
    (root / "desk/self").symlink_to(".")
    (leaf / "loop").symlink_to(".")
    skills, findings = scan(root)
    assert not findings
    assert list(skills) == ["alpha"]
    assert [i.real for i in skills["alpha"].installs] == [leaf]
    assert skills["alpha"].skill_md == root / "desk/alpha/SKILL.md"


def test_flat_precedence_same_name_copies_and_duplicate_route(tmp_path):
    root = tmp_path / "skills"
    flat = install(root / "sample")
    other = install(root / "a/sample", "Different instructions.")
    (root / "b").mkdir()
    (root / "b/sample").symlink_to(flat)
    skills, findings = scan(root)
    assert [i.path for i in skills["sample"].installs] == [flat, other]
    assert findings == {("sample", "diverged")}


@pytest.mark.parametrize("label, runtime", [
    ("claude", "claude"), ("project:.claude", "claude"), ("plugin:example", "claude"),
    ("custom", "codex"),
])
def test_other_layouts_remain_flat(tmp_path, label, runtime):
    install(tmp_path / "desk/alpha")
    install(tmp_path / "beta")
    roots = [inventory.Root(label, tmp_path, frozenset({runtime}))]
    skills = inventory.discover(roots)
    assert list(skills) == ["beta"]
    findings = [(f.skill, f.code) for f in broken.check(skills, roots)]
    assert findings == ([] if label.startswith("plugin:") else [("desk", "no_skill_md")])


@pytest.mark.parametrize("limit", ["MAX_DIRECTORIES", "MAX_ENTRIES"])
def test_scan_budget_is_per_root_and_warns(tmp_path, monkeypatch, limit):
    from skill_checkup import layout

    monkeypatch.setattr(layout, limit, 2)
    root = tmp_path / "skills"
    for name in ("first", "second", "third"):
        install(root / name)
    extra = tmp_path / "extra"
    install(extra / "additional")
    roots = [inventory.Root("agents", root, frozenset({"codex"})),
             inventory.Root("codex", extra, frozenset({"codex"}))]
    with pytest.warns(UserWarning, match="Incomplete skill scan"):
        skills = inventory.discover(roots)
    assert "additional" in skills and len(skills) == 3


def test_alias_before_real_directory_does_not_rename_skill(tmp_path):
    leaf = install(tmp_path / "tools/review")
    (leaf.parent / "alias").symlink_to(leaf)
    skills, findings = scan(tmp_path)
    assert list(skills) == ["review"]
    assert not findings


@pytest.mark.parametrize("resource", ["scripts", "references"])
def test_missing_skill_reports_install_not_its_assets(tmp_path, resource):
    install(tmp_path / "group/good")
    for folder in ("unfinished", "group/interrupted"):
        (tmp_path / folder / resource / "nested").mkdir(parents=True)
    assert scan(tmp_path)[1] == {
        ("unfinished", "no_skill_md"), ("group/interrupted", "no_skill_md"),
    }


def test_digest_does_not_follow_a_group_backlink_into_siblings(tmp_path):
    first = install(tmp_path / "a/review")
    install(tmp_path / "a/other")
    install(tmp_path / "b/review")
    (first / "back").symlink_to(first.parent)
    skills, findings = scan(tmp_path)
    assert len(skills["review"].installs) == 2
    assert not findings


def test_truncated_branch_does_not_hide_unrelated_damage(tmp_path, monkeypatch):
    from skill_checkup import layout

    (tmp_path / "empty").mkdir()
    (tmp_path / "group").mkdir()
    (tmp_path / "group/file").touch()
    (tmp_path / "group/other").touch()
    monkeypatch.setattr(layout, "MAX_ENTRIES", 3)
    with pytest.warns(UserWarning, match="Incomplete skill scan"):
        _, findings = scan(tmp_path)
    assert findings == {("empty", "no_skill_md")}
