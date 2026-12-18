"""Current Claude Code project-local visibility evidence, not runtime state."""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .behavior import Miss
    from .inventory import Skill


_MODES = {"off", "user-invocable-only", "name-only"}
_FIRST_PARTY_ROOTS = {"claude", "project:.claude"}


@dataclass(frozen=True)
class LocalVisibility:
    project: Path
    modes: dict[str, str]

    def modes_for_skills(self, skills: dict[str, Skill]) -> dict[str, tuple[str, bool]]:
        installs = {
            name: [i for i in skill.installs if "claude" in i.runtimes and i.root in _FIRST_PARTY_ROOTS]
            for name, skill in skills.items()
        }
        counts = Counter(
            name for items in installs.values() for i in items
            for name in {i.path.name, i.declared_name} if name
        )
        matched = {}
        for skill_name, items in installs.items():
            if len(items) != 1:
                continue
            item = items[0]
            folder = item.path.name
            # A custom frontmatter alias can collide with another skill. Do
            # not infer effective identity, plugin namespaces, or synced skills.
            if (folder.casefold() in {"synced", "anthropic-skills"} or ":" in folder
                    or skill_name != folder or item.declared_name not in {"", folder}
                    or counts[folder] != 1):
                continue
            if folder in self.modes:
                # The historical corpus uses the first discovered copy's
                # description, which could be a different Codex description.
                same_description = item.description == skills[skill_name].description
                matched[skill_name] = (self.modes[folder], same_description)
        return matched

    def limits(self, mode: str, same_description: bool, miss: Miss) -> bool:
        if miss.turn.session.runtime != "claude" or Path(miss.turn.cwd) != self.project:
            return False
        if miss.kind == "similar" and not same_description:
            return False
        # A name-only skill can still be selected by name; its description is hidden.
        return mode in {"off", "user-invocable-only"} or (mode == "name-only" and miss.kind == "similar")


def _unique_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("ambiguous JSON keys")
        result[key] = value
    return result


def load_local(project: Path) -> LocalVisibility | None:
    """Read only the current project's local file, without resolving other scopes."""
    project = project.absolute()
    path = project / ".claude" / "settings.local.json"
    try:
        raw = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique_keys)
    except (OSError, ValueError, RecursionError):
        return None
    values = raw.get("skillOverrides") if isinstance(raw, dict) else None
    if not isinstance(values, dict):
        return None
    modes = {name: mode for name, mode in values.items() if isinstance(mode, str) and mode in _MODES}
    return LocalVisibility(project, modes) if modes else None
