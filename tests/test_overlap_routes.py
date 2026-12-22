"""Do not suppress a competing pair when the route names a different skill."""

from pathlib import Path

import pytest

from skill_checkup.inventory import Skill
from skill_checkup.overlap import find


@pytest.mark.parametrize("name, route, competes", [
    ("draft-notes", "use draft-notes-v2", True),
    ("draft-notes", "see team-draft-notes", True),
    ("draft-notes", "use Draft-Notes.", False),
    ("draft-notes", "改用draft-notes处理", False),
    ("notes", "use notes-export", True),
    ("notes", "use notes.", False),
    ("notes", "see `notes`", False),
    ("notes", "改用notes处理", False),
    ("notes", "改用notes-export处理", True),
    ("team:notes", "use team:notes-export", True),
    ("team:notes", "use team:notes.", False),
])
def test_exact_routing_target(name, route, competes):
    shared = "Organize weekly project decisions, meeting highlights and action items."
    skills = {
        name: Skill(name, shared, {}, "", Path("SKILL.md")),
        "scribe": Skill("scribe", f"{shared} For exports, {route}", {}, "", Path("SKILL.md")),
    }
    assert bool(find(skills)) == competes
