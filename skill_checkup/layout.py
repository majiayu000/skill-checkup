"""Shared skill candidates and incomplete installations for inventory and diagnostics."""

from __future__ import annotations

import os
import stat
import warnings
from collections import defaultdict, deque
from collections.abc import Iterator
from itertools import islice
from pathlib import Path

MAX_DEPTH = 6
MAX_DIRECTORIES = 2_000
MAX_ENTRIES = 20_000


def entries(path: Path, grouped: bool) -> Iterator[tuple[Path, str]]:
    """Yield (directory, status). Only Codex host roots support groups."""
    if not grouped:
        for child in sorted(path.iterdir()):
            if child.name.startswith("."):
                continue
            if child.is_symlink() and not child.exists():
                yield child, "dangling_link"
            elif child.is_dir():
                yield child, "skill" if (child / "SKILL.md").is_file() else "no_skill_md"
        return

    # Breadth first: a flat install wins over a longer route to the same
    # directory, and a deeper alias cannot consume the target's depth budget.
    root = path.resolve()
    pending = deque([(path, root, 0)])
    seen = {root}
    parents: dict[Path, set[Path]] = defaultdict(set)
    folders = []
    loaded = set()
    remaining = MAX_ENTRIES
    incomplete = set()
    while pending:
        parent, target, depth = pending.popleft()
        try:
            with os.scandir(parent) as items:
                children = [Path(item.path) for item in islice(items, remaining + 1)]
        except OSError:
            incomplete.add(target)
            continue
        if len(children) > remaining:
            incomplete.add(target)
            children.pop()
        remaining -= len(children)
        # Prefer the actual directory over a sibling alias.
        for child in sorted(children, key=lambda p: (p.is_symlink(), p.name)):
            if child.name.startswith("."):
                continue
            try:
                if child.is_symlink() and not child.exists():
                    yield child, "dangling_link"
                    continue
                if not child.is_dir():
                    continue
                real = child.resolve(strict=True)
            except (OSError, RuntimeError):
                incomplete.add(target)
                continue
            if real != root:
                parents[real].add(target)
            if real in seen:
                continue
            if len(seen) > MAX_DIRECTORIES:
                incomplete.add(target)
                break
            seen.add(real)
            marker = child / "SKILL.md"
            try:
                # stat preserves permission failures even on Python versions
                # whose is_file()/exists() suppress filesystem errors.
                try:
                    is_skill = stat.S_ISREG(marker.stat().st_mode)
                    may_group = False
                except FileNotFoundError:
                    is_skill = False
                    may_group = not marker.is_symlink()
            except OSError:
                incomplete.add(real)
                continue
            if is_skill:
                # A skill owns its scripts, references and other asset folders.
                loaded.add(real)
                yield child, "skill"
            else:
                folders.append((child, real, target))
                if may_group:
                    if depth + 1 < MAX_DEPTH:
                        pending.append((child, real, depth + 1))
                    else:
                        incomplete.add(real)
        if not remaining or len(seen) > MAX_DIRECTORIES:
            incomplete.update(real for _, real, _ in pending)
            break

    if incomplete:
        # Do not claim a folder has no skills after an incomplete search.
        warnings.warn(f"Incomplete skill scan under {path}: traversal limit or unreadable directory")

    # Mark containers along every route, including aliases. In a branch with
    # no skills report its top folder, not arbitrary resources like scripts/.
    containers = _ancestors(loaded, parents) | {root}
    uncertain = _ancestors(incomplete, parents)
    for child, real, target in folders:
        if target in containers and real not in containers and real not in uncertain:
            yield child, "no_skill_md"


def _ancestors(start: set[Path], parents: dict[Path, set[Path]]) -> set[Path]:
    result = start.copy()
    pending = list(start)
    while pending:
        for parent in parents.get(pending.pop(), ()):
            if parent not in result:
                result.add(parent)
                pending.append(parent)
    return result
