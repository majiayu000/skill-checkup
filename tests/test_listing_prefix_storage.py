"""Keep budget listing prefixes bounded without copying unlisted suffixes."""
from pathlib import Path
import tracemalloc

from skill_checkup import budget, inventory


def fixture(description, when):
    path = Path("/synthetic/skill/SKILL.md")
    value = inventory.Skill("skill", description, {"when_to_use": when}, "", path)
    value.installs.append(inventory.Install("fixture", frozenset({"claude", "codex"}),
                                            path.parent, path.parent, False, "fixture"))
    return value


def test_budget_analyze_bounds_listing_scratch():
    # The pre-existing descriptions are not measured: only estimation work.
    skill = fixture("a" * 2_000_000, "界" * 2_000_000)
    tracemalloc.start()
    try:
        result = budget.analyze({"skill": skill}, {"skill": 4}, 100)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert result == [
        budget.RuntimeBudget("claude", 100, 1545, [budget.Entry("skill", 1536, 384, 4, True)]),
        budget.RuntimeBudget("codex", 100, 1545, [budget.Entry("skill", 1536, 384, 4)]),
    ]
    print(f"listing peak bytes={peak}")
    assert peak < 500_000


def test_listing_prefix_keeps_exact_previous_text():
    for glyph in ("a", "界", "🙂", "\n"):
        for length in (0, 1, 2, 1534, 1535, 1536, 1537, 4096):
            desc = glyph * length
            for when in ("", "x", " 界🙂", glyph * 4096):
                previous = (f"{desc} {when}" if when else desc)[:budget.PER_SKILL_CAP]
                assert budget.listing_text(fixture(desc, when)) == previous

def test_listing_keeps_legacy_format_for_non_string_values():
    # Inventory's YAML subset always returns strings, but manually constructed
    # Skill objects can carry values from another parser.
    for desc in ("", "x" * 1534, "x" * 1535, "x" * 1536, "x" * 1537):
        for when in (None, False, True, 0, 42, [], [1, 2], {}, {"x": 1}):
            previous = (f"{desc} {when}" if when else desc)[:budget.PER_SKILL_CAP]
            assert budget.listing_text(fixture(desc, when)) == previous


def test_inventory_scalar_lookalikes_are_strings():
    for scalar in ("false", "true", "0", "42", "[]", "[1, 2]", "{}", "{x: 1}"):
        frontmatter, _ = inventory.parse_frontmatter(f"---\nwhen_to_use: {scalar}\n---\n")
        assert type(frontmatter["when_to_use"]) is str
        assert frontmatter["when_to_use"] == scalar
        skill = fixture("description", frontmatter["when_to_use"])
        assert budget.listing_text(skill) == f"description {scalar}"
