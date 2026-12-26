"""Listing-budget estimates should reflect the runtime whose listing is being estimated."""

import pytest

from skill_checkup import config, inventory, report, sessions


@pytest.mark.parametrize("claude_count,codex_count,expected", [(1, 5, "codex-busy"), (6, 5, "codex-busy"), (0, 5, "claude-busy")])
def test_claude_drop_estimate_ignores_codex_usage(tmp_path, claude_count, codex_count, expected):
    root = tmp_path / "skills"
    for name in ("claude-busy", "codex-busy"):
        folder = root / name
        folder.mkdir(parents=True)
        (folder / "SKILL.md").write_text(
            f"---\nname: {name}\ndescription: {'x' * 300}\n---\n\nFixture.\n", encoding="utf-8"
        )
    roots = [inventory.Root("shared", root, frozenset({"claude", "codex"}))]
    skills = inventory.discover(roots)
    claude = sessions.Session("claude", "claude-fixture", "", "", events=[
        ["skill", "", "claude-busy", "tool"] for _ in range(claude_count)
    ])
    codex = sessions.Session("codex", "codex-fixture", "", "", events=[
        ["skill", "", "codex-busy", "dollar"] for _ in range(codex_count)
    ])
    # When Claude has no usage history, its deterministic alphabetical tie-break
    # chooses claude-busy first independently of the Codex counts.
    result = report.build(report.Inputs(
        skills, roots, [], [claude, codex], 30, 400, 10000, config.Config()
    ))
    assert result.data["uses"] == {"claude-busy": claude_count, "codex-busy": codex_count}
    assert result.data["uses_by_runtime"]["codex-busy"] == {"claude": 0, "codex": codex_count}
    assert result.data["budget"][0]["dropped"] == [expected]
    assert result.data["budget"][1]["dropped"] == []
    assert f"Descriptions likely dropped at 10,000 tokens (least used first): `{expected}`" in result.markdown


def test_claude_trim_actions_only_recommend_claude_visible_skills(tmp_path):
    roots = []
    for runtime, entries in (
        ("claude", {"claude-heavy": 550}),
        ("codex", {f"codex-heavy-{i}": 600 + i for i in range(6)}),
    ):
        root = tmp_path / runtime
        roots.append(inventory.Root(runtime, root, frozenset({runtime})))
        for name, size in entries.items():
            folder = root / name
            folder.mkdir(parents=True)
            (folder / "SKILL.md").write_text(
                f"---\nname: {name}\ndescription: {'x' * size}\n---\n",
                encoding="utf-8",
            )
    result = report.build(report.Inputs(
        inventory.discover(roots), roots, [], [], 30, 100, 10000, config.Config()
    ))
    assert result.data["budget"][0]["dropped"] == ["claude-heavy"]
    assert "1 are over 500 chars" in result.markdown
    assert "- [ ] Shorten the description of `claude-heavy` (550 chars)" in result.markdown
    assert "- [ ] Shorten the description of `codex-heavy-" not in result.markdown
    # The all-runtime informational list should retain the Codex entries.
    assert "- `codex-heavy-5` 605 chars" in result.markdown
