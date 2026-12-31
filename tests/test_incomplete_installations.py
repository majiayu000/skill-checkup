"""A report can contain useful findings even when no valid skills load."""
import json

from skill_checkup.__main__ import main


def setup_home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.chdir(tmp_path)
    root = tmp_path / ".claude/skills"
    root.mkdir(parents=True)
    return root


def test_incomplete_installations_still_get_reports(tmp_path, monkeypatch, capsys):
    root = setup_home(tmp_path, monkeypatch)
    (root / "unfinished").mkdir()
    (root / "stale").symlink_to(root / "gone", target_is_directory=True)
    assert main(["--no-claude", "--no-codex", "--lang", "en", "--out", "full.md",
                 "--json", "full.json", "--summary-json", "safe.json", "--anonymize"]) == 0
    assert "| Broken | 2 high-confidence, 2 in total |" in capsys.readouterr().out
    report = (tmp_path / "full.md").read_text()
    assert "`unfinished`" in report and "`stale`" in report
    data = json.loads((tmp_path / "full.json").read_text())
    assert data["skills"] == 0
    assert {(f["skill"], f["code"]) for f in data["findings"]} == {
        ("unfinished", "no_skill_md"), ("stale", "dangling_link"),
    }
    safe = (tmp_path / "safe.json").read_text()
    assert "unfinished" not in safe and "stale" not in safe
    assert len(json.loads(safe)["findings"]) == 2


def test_only_incomplete_directory_can_be_acknowledged(tmp_path, monkeypatch, capsys):
    root = setup_home(tmp_path, monkeypatch)
    (root / "parked").mkdir()
    cfg = tmp_path / "config/skill-checkup/config.json"
    cfg.parent.mkdir(parents=True)
    cfg.write_text(json.dumps({"known_issues": {"dead-link": {"parked": "temporary"}}}))
    assert main(["--no-claude", "--no-codex", "--lang", "en", "--out", "-"]) == 0
    out = capsys.readouterr().out
    assert "| Broken | 0 high-confidence, 1 in total |" in out
    assert "`parked`" in out and "(temporary)" in out


def test_truly_empty_or_managed_only_root_keeps_guidance(tmp_path, monkeypatch, capsys):
    root = setup_home(tmp_path, monkeypatch)
    for ignore in ("synced", ".metadata"):
        (root / ignore).mkdir()
    assert main(["--no-claude", "--no-codex", "--lang", "en", "--out", "empty.md"]) == 0
    assert "No skills found" in capsys.readouterr().out
    assert not (tmp_path / "empty.md").exists()


def test_skill_md_directory_alone_gets_a_report(tmp_path, monkeypatch):
    root = setup_home(tmp_path, monkeypatch)
    (root / "wrong" / "SKILL.md").mkdir(parents=True)

    assert main(["--no-claude", "--no-codex", "--lang", "en", "--out", "full.md",
                 "--json", "full.json"]) == 0
    report = (tmp_path / "full.md").read_text()
    assert "`wrong`" in report and "not a regular file" in report
    data = json.loads((tmp_path / "full.json").read_text())
    assert data["skills"] == 0
    assert [(f["skill"], f["code"]) for f in data["findings"]] == [("wrong", "no_skill_md")]


def test_skill_md_directory_reported_alongside_valid_file_link(tmp_path, monkeypatch):
    root = setup_home(tmp_path, monkeypatch)
    (root / "wrong" / "SKILL.md").mkdir(parents=True)
    (root / "linked").mkdir()
    target = tmp_path / "doc.md"
    target.write_text("---\nname: linked\ndescription: Sort rows by date\n---\nSort rows.")
    (root / "linked" / "SKILL.md").symlink_to(target)

    assert main(["--no-claude", "--no-codex", "--lang", "zh", "--out", "full.md",
                 "--json", "full.json"]) == 0
    report = (tmp_path / "full.md").read_text()
    assert "`wrong`" in report and "不是普通文件" in report
    data = json.loads((tmp_path / "full.json").read_text())
    assert data["skills"] == 1
    assert [(f["skill"], f["code"]) for f in data["findings"]] == [("wrong", "no_skill_md")]
