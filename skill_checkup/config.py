"""Optional per-user settings. Everything works without a config file.

~/.config/skill-checkup/config.json (or $XDG_CONFIG_HOME/skill-checkup/config.json):

{
  "deprecated_roots": ["~/.old-skill-registry"],
  "known_issues": {"deprecated-root": {"some-skill": "why it is accepted for now"}}
}
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path


def config_path() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "skill-checkup" / "config.json"


@dataclass
class Config:
    deprecated_roots: list[Path] = field(default_factory=list)
    known_issues: dict[str, dict[str, str]] = field(default_factory=dict)


def load(path: Path | None = None) -> Config:
    """Read optional settings, ignoring malformed entries rather than the whole report."""
    path = path or config_path()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return Config()
    if not isinstance(raw, dict):
        return Config()

    root_values = raw.get("deprecated_roots")
    roots = ([Path(os.path.expanduser(p)) for p in root_values if isinstance(p, str) and p]
             if isinstance(root_values, list) else [])
    known_values = raw.get("known_issues")
    known = {}
    if isinstance(known_values, dict):
        known = {
            kind: {name: reason for name, reason in reasons.items() if isinstance(reason, str) and reason}
            for kind, reasons in known_values.items() if isinstance(reasons, dict)
        }
    return Config(deprecated_roots=roots, known_issues=known)
