"""Plugin metadata is optional: keep the report and other valid installs."""

import json

import pytest

from skill_checkup.__main__ import main
from skill_checkup.inventory import plugin_roots


def write_metadata(home, settings, installed):
    root = home / ".claude"
    (root / "plugins").mkdir(parents=True)
    (root / "settings.json").write_text(json.dumps(settings), encoding="utf-8")
    (root / "plugins/installed_plugins.json").write_text(json.dumps(installed), encoding="utf-8")


@pytest.mark.parametrize("settings, installed", [
    (None, {}),
    ({}, []),
    ({"enabledPlugins": ["demo@m"]}, {}),
    ({}, {"plugins": "unknown"}),
])
def test_unusable_plugin_maps_are_ignored(tmp_path, settings, installed):
    write_metadata(tmp_path, settings, installed)
    assert plugin_roots(tmp_path) == []


@pytest.mark.parametrize("bad", [None, "stale", {"installPath": None}, {"installPath": ["folder"]}])
def test_report_keeps_valid_install_after_malformed_record(tmp_path, monkeypatch, bad):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    for name in ("demo", "other", "off"):
        folder = tmp_path / name / "skills" / name
        folder.mkdir(parents=True)
        (folder / "SKILL.md").write_text(
            f"---\nname: {name}\ndescription: useful example\n---\n", encoding="utf-8")
    write_metadata(tmp_path, {"enabledPlugins": {"demo@m": True, "other@m": True, "off@m": False}}, {
        "plugins": {
            "demo@m": [bad, {"installPath": str(tmp_path / "demo")}],
            "other@m": [{"installPath": str(tmp_path / "other")}],
            "off@m": [{"installPath": str(tmp_path / "off")}],
        },
    })

    out = tmp_path / "report.json"
    assert main(["--no-claude", "--no-codex", "--out", "-", "--json", str(out)]) == 0
    assert set(json.loads(out.read_text(encoding="utf-8"))["uses"]) == {"demo", "other"}
