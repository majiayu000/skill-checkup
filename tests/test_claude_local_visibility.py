"""Behavioral reports distinguish current Claude local visibility without rewriting history."""

import hashlib
import json

import pytest

from skill_checkup import sessions
from skill_checkup.__main__ import main


NAME = "review-summarizer"
TEXT = "Summarize review comments categorize duplicate suggestions group unresolved questions and draft follow-up notes"


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def install(root, body="Summarize the notes."):
    write(root / NAME / "SKILL.md", f"---\nname: {NAME}\ndescription: {TEXT}\n---\n{body}\n")


class Fixture:
    def __init__(self, root):
        self.root = root
        self.home = root / "home"
        self.project = root / "project"
        self.project.mkdir()
        self.settings = self.project / ".claude/settings.local.json"

    def mode(self, mode):
        write(self.settings, json.dumps({"skillOverrides": {NAME: mode}, "other": "private-value"}))

    def claude(self, *rows):
        write(self.home / ".claude/projects/test/claude.jsonl", "".join(
            json.dumps({"type": "user", "entrypoint": "cli", "cwd": str(cwd),
                        "timestamp": f"2099-01-01T00:{i:02d}:00Z", "message": {"content": text}}) + "\n"
            for i, (cwd, text) in enumerate(rows)
        ))

    def codex(self):
        write(self.home / ".codex/sessions/2099/01/01/codex.jsonl", "".join(
            json.dumps(line) + "\n" for line in (
                {"type": "session_meta", "payload": {"id": "synthetic", "cwd": str(self.project)}},
                {"type": "event_msg", "timestamp": "2099-01-01T00:00:00Z", "payload": {
                    "type": "user_message", "message": TEXT}},
            )
        ))

    def report(self, lang="en"):
        report_path = self.root / "report.md"
        json_path = self.root / "report.json"
        shared_path = self.root / "shared.json"
        assert main(["--lang", lang, "--out", str(report_path), "--json", str(json_path),
                     "--summary-json", str(shared_path), "--anonymize"]) == 0
        return report_path.read_text(encoding="utf-8"), json.loads(json_path.read_text()), shared_path.read_text()


@pytest.fixture
def run(tmp_path, monkeypatch):
    fixture = Fixture(tmp_path)
    monkeypatch.setenv("HOME", str(fixture.home))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    monkeypatch.delenv("CODEX_HOME", raising=False)
    monkeypatch.chdir(fixture.project)
    return fixture


def test_off_distinguishes_local_visibility_from_a_description_miss(run):
    install(run.project / ".claude/skills")
    run.mode("off")
    run.claude((run.project, TEXT))
    markdown, data, shared = run.report()
    assert data["missed"] == {NAME: 1}  # historical observation is retained
    assert data["current_claude_local_visibility"] == [
        {"skill": NAME, "mode": "off", "named": 0, "similar": 1},
    ]
    assert data["skills"] == 1 and data["uses"] == {NAME: 0}
    assert f"- `{NAME}` (Unused): requests 1, similar 1" not in markdown
    assert f"- `{NAME}` (`off`): requests 1, similar 1" in markdown
    assert "not evidence of what Claude loaded at the time" in markdown
    assert NAME not in shared and "private-value" not in shared and str(run.root) not in shared
    anon = json.loads(shared)
    observed = anon["current_claude_local_visibility"][0]
    assert observed == {"skill": next(iter(anon["missed"])), "mode": "off", "named": 0, "similar": 1}
    zh, _, _ = run.report("zh")
    assert "不代表当时 Claude 实际加载的设置" in zh


@pytest.mark.parametrize("mode,named,similar", [
    ("off", 1, 1), ("user-invocable-only", 1, 1), ("name-only", 0, 1), ("on", 0, 0),
])
def test_current_modes_distinguish_named_and_description_matches(run, mode, named, similar):
    install(run.project / ".claude/skills")
    run.mode(mode)
    run.claude((run.project, f"Please use the {NAME} for my notes."), (run.project, TEXT))
    markdown, data, _ = run.report()
    assert data["missed"] == {NAME: 2}
    if named or similar:
        assert data["current_claude_local_visibility"] == [
            {"skill": NAME, "mode": mode, "named": named, "similar": similar},
        ]
    else:
        assert "current_claude_local_visibility" not in data
    if mode == "name-only":
        assert f"- `{NAME}` (Unused): requests 1, named 1" in markdown


def test_current_project_evidence_does_not_filter_other_projects_or_codex(run):
    install(run.project / ".claude/skills")
    install(run.home / ".agents/skills", "A deliberately different body.")
    run.mode("off")
    run.claude((run.project, TEXT), (run.root / "neighbor", TEXT), (".", TEXT), ("", TEXT))
    run.codex()
    markdown, data, _ = run.report()
    assert data["missed"] == {NAME: 5}
    assert data["current_claude_local_visibility"] == [
        {"skill": NAME, "mode": "off", "named": 0, "similar": 1},
    ]
    assert f"- `{NAME}` (Unused): requests 4, similar 4" in markdown
    assert data["skills"] == 1
    assert any(x["skill"] == NAME and x["kind"] == "diverged" for x in data["findings"])
    assert data["uses_by_runtime"] == {NAME: {"claude": 0, "codex": 0}}


@pytest.mark.parametrize("raw", [
    None, '{"skillOverrides": ', "[]", '{"skillOverrides":[]}',
    '{"skillOverrides":{"review-summarizer":["off"]}}',
    '{"skillOverrides":{"Review-Summarizer":"off"}}',
    '{"skillOverrides":{"review-summarizer":"hidden"}}',
    '{"skillOverrides":{"review-summarizer":"on","review-summarizer":"off"}}',
])
def test_absent_malformed_and_nonmatching_entries_leave_history_unqualified(run, raw):
    install(run.project / ".claude/skills")
    # A different settings source is intentionally out of scope.
    write(run.project / ".claude/settings.json", json.dumps({"skillOverrides": {NAME: "off"}}))
    if raw is not None:
        write(run.settings, raw)
    run.claude((run.project, TEXT))
    markdown, data, _ = run.report()
    assert data["missed"] == {NAME: 1} and "current_claude_local_visibility" not in data
    assert f"- `{NAME}` (Unused): requests 1, similar 1" in markdown


def test_plugin_skill_is_not_matched_by_a_local_override(run):
    plugin = run.home / "plugin"
    install(plugin / "skills")
    write(run.home / ".claude/settings.json", json.dumps({"enabledPlugins": {"test@local": True}}))
    write(run.home / ".claude/plugins/installed_plugins.json", json.dumps({
        "plugins": {"test@local": [{"installPath": str(plugin)}]},
    }))
    run.mode("off")
    run.claude((run.project, TEXT))
    markdown, data, _ = run.report()
    assert data["skills"] == 1
    assert data["missed"] == {NAME: 1} and "current_claude_local_visibility" not in data
    assert f"- `{NAME}` (Unused): requests 1, similar 1" in markdown


def test_same_name_claude_copies_are_not_assumed_resolved(run):
    install(run.home / ".claude/skills")
    install(run.project / ".claude/skills", "A deliberately different body.")
    run.mode("off")
    run.claude((run.project, TEXT))
    _, data, _ = run.report()
    assert data["missed"] == {NAME: 1} and "current_claude_local_visibility" not in data
    assert any(x["kind"] == "diverged" for x in data["findings"])



def test_legacy_claude_cache_refreshes_row_scope_before_classifying(run):
    install(run.project / ".claude/skills")
    run.mode("off")
    run.claude((run.project, TEXT), ("", TEXT))
    source = run.home / ".claude/projects/test/claude.jsonl"
    stat = source.stat()
    key = hashlib.sha1(str(source).encode()).hexdigest()
    cached = sessions.cache_dir() / f"{key}.json"
    old = sessions.Session("claude", "claude", str(run.project), str(source), events=[
        ["user", f"2099-01-01T00:0{i}:00Z", TEXT] for i in range(2)
    ])
    write(cached, json.dumps({"stamp": [stat.st_mtime_ns, stat.st_size], "session": old.__dict__}))
    _, data, _ = run.report()
    assert data["missed"] == {NAME: 2}
    assert data["current_claude_local_visibility"] == [
        {"skill": NAME, "mode": "off", "named": 0, "similar": 1},
    ]
    persisted = json.loads(cached.read_text())["session"]["events"]
    assert [row[3] for row in persisted] == [str(run.project), ""]
    _, warm, _ = run.report()
    assert warm == data


@pytest.mark.parametrize("custom_folder", [NAME, "another-skill"])
def test_custom_name_or_alias_collision_does_not_guess_runtime_identity(run, custom_folder):
    install(run.project / ".claude/skills")
    if custom_folder == NAME:
        alias = "summarize-pr"
        description = TEXT
    else:
        alias = NAME
        description = "Translate subtitle timings and review punctuation for foreign language audio tracks."
    write(run.project / ".claude/skills" / custom_folder / "SKILL.md",
          f"---\nname: {alias}\ndescription: {description}\n---\nSynthetic instructions.\n")
    run.mode("off")
    run.claude((run.project, TEXT))
    markdown, data, _ = run.report()
    assert data["missed"] == {NAME: 1} and "current_claude_local_visibility" not in data
    assert f"- `{NAME}` (Unused): requests 1, similar 1" in markdown


@pytest.mark.parametrize("mode,want_named", [("off", 1), ("user-invocable-only", 1), ("name-only", 0)])
def test_codex_only_descriptor_is_not_a_claude_visibility_match(run, mode, want_named):
    # Global Codex is discovered before project Claude and supplies the aggregate lexicon.
    install(run.home / ".agents/skills")
    claude = run.project / ".claude/skills" / NAME / "SKILL.md"
    different = "Translate subtitle timings and review punctuation for foreign language audio tracks."
    write(claude, f"---\nname: {NAME}\ndescription: {different}\n---\nSynthetic Claude copy.\n")
    run.mode(mode)
    run.claude((run.project, TEXT), (run.project, f"Please use the {NAME} for my notes."))
    run.codex()
    markdown, data, _ = run.report()
    assert data["missed"] == {NAME: 3}  # unchanged aggregate history from both runtimes
    assert any(x["kind"] == "diverged" for x in data["findings"])
    if want_named:
        assert data["current_claude_local_visibility"] == [
            {"skill": NAME, "mode": mode, "named": 1, "similar": 0},
        ]
    else:
        assert "current_claude_local_visibility" not in data
    assert "similar 2" in markdown
