"""Grouped discovery must qualify incomplete scans, not crash or report absence."""
import json

import pytest

from skill_checkup.__main__ import main


def install(folder):
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text(
        f"---\nname: {folder.name}\ndescription: Proofread the document.\n---\nReview the document.",
        encoding="utf-8",
    )


@pytest.mark.parametrize("mode", ["unreadable", "capped-alone", "capped-sibling", "file-unreadable"])
def test_incomplete_grouped_scan(tmp_path, monkeypatch, mode):
    home = tmp_path / "home"
    project = tmp_path / "project"
    project.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("CODEX_HOME", str(home / ".codex"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / "config"))
    monkeypatch.chdir(project)
    root = home / ".agents" / "skills"
    install(root / "ordinary")
    (root / "empty").mkdir()
    (root / "back").symlink_to(root)
    blocked = root / "group" / "blocked"
    if mode == "unreadable":
        install(root / "group" / "sibling")
        install(blocked / "ignored")
        blocked.chmod(0)
        try:
            (blocked / "SKILL.md").stat()
        except PermissionError:
            pass
        else:
            blocked.chmod(0o700)
            pytest.skip("Permission denial unavailable")
    elif mode == "file-unreadable":
        blocked = root / "hidden" / "SKILL.md"
        install(blocked.parent)
        blocked.chmod(0)
        try:
            blocked.read_text()
        except PermissionError:
            pass
        else:
            blocked.chmod(0o600)
            pytest.skip("Permission denial unavailable")
    else:
        install(root / "group/a/b/c/d/f/seventh")
        if mode == "capped-sibling":
            install(root / "group/a/b/c/d/sixth")
    try:
        with pytest.warns(UserWarning, match="Incomplete skill scan"):
            assert main(["--no-claude", "--no-codex", "--lang", "en", "--json", "report.json"]) == 0
        data = json.loads((project / "report.json").read_text())
        assert not data["sessions"]
        assert data["skills"] == (1 if mode in {"capped-alone", "file-unreadable"} else 2)
        assert [(f["skill"], f["code"]) for f in data["findings"]] == [("empty", "no_skill_md")]
    finally:
        if mode in {"unreadable", "file-unreadable"}:
            blocked.chmod(0o700)
