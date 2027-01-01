"""Discover installed skills across agent roots and parse their SKILL.md frontmatter."""

from __future__ import annotations

import hashlib
import json
import os
import re
import warnings
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

from .layout import entries

SKIP_DIRS = {"__pycache__", ".pytest_cache", "node_modules", ".git", ".venv"}


@dataclass(frozen=True)
class Root:
    label: str  # shown in reports, e.g. "claude", "project:.agents", "plugin:superpowers"
    path: Path
    runtimes: frozenset[str]  # which agents load skills from here: "claude", "codex"

    @property
    def grouped(self) -> bool:
        return self.label in {"agents", "codex", "project:.agents"} and self.runtimes == {"codex"}


def default_roots(home: Path | None = None, cwd: Path | None = None) -> list[Root]:
    """User roots, the current project's roots, and skills from enabled Claude Code plugins."""
    home = home or Path.home()
    roots = [
        Root("claude", home / ".claude" / "skills", frozenset({"claude"})),
        Root("agents", home / ".agents" / "skills", frozenset({"codex"})),
        Root("codex", home / ".codex" / "skills", frozenset({"codex"})),
    ]
    if cwd and cwd.resolve() != home.resolve():
        roots.append(Root("project:.claude", cwd / ".claude" / "skills", frozenset({"claude"})))
        roots.append(Root("project:.agents", cwd / ".agents" / "skills", frozenset({"codex"})))
    roots.extend(plugin_roots(home))
    return [r for r in roots if r.path.is_dir()]


def plugin_roots(home: Path) -> list[Root]:
    """Skills shipped by Claude Code plugins that are enabled in ~/.claude/settings.json."""
    try:
        settings = json.loads((home / ".claude" / "settings.json").read_text(encoding="utf-8"))
        installed = json.loads((home / ".claude" / "plugins" / "installed_plugins.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    enabled = settings.get("enabledPlugins") if isinstance(settings, dict) else None
    plugins = installed.get("plugins") if isinstance(installed, dict) else None
    if not isinstance(enabled, dict) or not isinstance(plugins, dict):
        return []
    out = []
    for key, entries in plugins.items():
        if enabled.get(key) is not True or not isinstance(entries, list):
            continue
        for entry in entries:
            location = entry.get("installPath") if isinstance(entry, dict) else None
            if not isinstance(location, str) or not location:
                continue
            path = Path(location) / "skills"
            if path.is_dir():
                out.append(Root(f"plugin:{key.split('@')[0]}", path, frozenset({"claude"})))
                break
    return out


@dataclass
class Install:
    root: str
    runtimes: frozenset[str]
    path: Path  # path inside the root (may be a symlink)
    real: Path
    is_link: bool
    digest: str
    declared_name: str = ""
    description: str = ""


@dataclass
class Skill:
    name: str
    description: str
    frontmatter: dict[str, str]
    body: str
    skill_md: Path
    installs: list[Install] = field(default_factory=list)
    problems: list[tuple[str, dict]] = field(default_factory=list)  # (code, params)
    body_line_offset: int = 0  # lines removed before the body, including blank lines

    @property
    def roots(self) -> list[str]:
        return [i.root for i in self.installs]

    @property
    def runtimes(self) -> set[str]:
        return set().union(*(i.runtimes for i in self.installs))

    @property
    def diverged(self) -> bool:
        """Several physical copies whose content differs (symlinks to one source don't count)."""
        return len({i.digest for i in self.installs}) > 1


FRONTMATTER_DELIMITER = re.compile(r"^---[ \t]*(?:\r?\n|\Z)", re.MULTILINE)


def _strip_scalar_comment(value: str) -> str:
    """Strip YAML inline comments outside the supported scalar's quotes."""
    quote = value[0] if value.startswith(("'", '"')) else None
    i = 1 if quote else 0
    while i < len(value):
        ch = value[i]
        if quote:
            if quote == '"' and ch == "\\":
                i += 2
                continue
            if ch == quote:
                if quote == "'" and value[i + 1:i + 2] == "'":
                    i += 2
                    continue
                quote = None
        elif ch == "#" and (i == 0 or value[i - 1].isspace()):
            return value[:i].rstrip()
        i += 1
    return value


def parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    """Minimal YAML subset: scalar keys, quoted strings and `>`/`|` blocks."""
    data, body, _ = _parse_frontmatter(text)
    return data, body


def _parse_frontmatter(text: str) -> tuple[dict[str, str], str, bool]:
    """Return metadata, body and whether the name is ambiguous."""
    opening = FRONTMATTER_DELIMITER.match(text)
    if opening is None:
        return {}, text, False
    closing = FRONTMATTER_DELIMITER.search(text, opening.end())
    if closing is None:
        return {}, text, False
    head = text[opening.end():closing.start()]
    body = re.sub(r"^(?:\r?\n)+", "", text[closing.end():])
    data: dict[str, str] = {}
    key, block, buf = None, False, []
    # Match only literal top-level keys, not text inside a multi-line value.
    names = {
        i for i, line in _mapping_lines(head)
        if re.match(r"""(?:name[ \t]*:|(?:'name'|"name")[ \t]*:(?:[ \t]|\r?$))""", line)
    }
    for i, line in enumerate(head.split("\n")):
        if block and (line.startswith((" ", "\t")) or not line.strip()):
            buf.append(line.strip())
            continue
        if block and key:
            data[key] = " ".join(x for x in buf if x)
            block, buf = False, []
        if ":" not in line or line.startswith((" ", "\t", "#")):
            continue
        key, _, val = line.partition(":")
        key, val = key.strip(), _strip_scalar_comment(val.strip())
        if key in ("name", "'name'", '"name"'):
            if i not in names or len(names) != 1:
                continue
            key = "name"
        if val in (">", "|", ">-", "|-", ">+", "|+"):
            block, buf = True, []
            continue
        if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
            val = val[1:-1]
        data[key] = val
    if block and key:
        data[key] = " ".join(x for x in buf if x)
    return data, body, len(names) > 1


def _points_back(folder: Path) -> bool:
    """os.walk with followlinks=True does not detect directory cycles."""
    if not folder.is_symlink():
        return False
    try:
        target = folder.resolve(strict=True)
        return any(parent.resolve() == target for parent in folder.parents)
    except (OSError, RuntimeError):
        return True


def dir_digest(path: Path) -> str:
    h = hashlib.sha256()
    for dirpath, dirnames, filenames in os.walk(path, followlinks=True):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS
                             and not _points_back(Path(dirpath, d)))
        for name in sorted(filenames):
            if name.endswith(".pyc") or name == ".DS_Store":
                continue
            fp = Path(dirpath, name)
            # NUL terminates the relative path (it cannot occur in a filename).
            # A tagged, fixed-size content hash also separates files and distinguishes
            # unreadable content from a literal file containing the old sentinel.
            h.update(str(fp.relative_to(path)).encode() + b"\0")
            try:
                content = hashlib.sha256(fp.read_bytes()).digest()
            except OSError:
                h.update(b"\0")
            else:
                h.update(b"\1" + content)
    return h.hexdigest()[:16]


def discover(roots: list[Root]) -> dict[str, Skill]:
    skills: dict[str, Skill] = {}
    for root in roots:
        if not root.path.is_dir():
            continue
        plugin = root.label.startswith("plugin:")
        for entry, status in entries(root.path, root.grouped):
            if status != "skill":
                continue
            skill_md = entry / "SKILL.md"
            try:
                text = skill_md.read_text(encoding="utf-8", errors="replace")
            except OSError:
                if root.grouped:
                    warnings.warn(f"Incomplete skill scan under {root.path}: unreadable SKILL.md")
                continue
            fm, body, duplicate_name = _parse_frontmatter(text)
            key = entry.name
            if plugin and key in skills and not skills[key].roots[0].startswith("plugin:"):
                key = f"{root.label[len('plugin:'):]}:{entry.name}"  # plugin copy shadowing a personal skill
            install = Install(
                root=root.label,
                runtimes=root.runtimes,
                path=entry,
                real=entry.resolve(),
                is_link=entry.is_symlink(),
                digest=dir_digest(entry.resolve()),
                declared_name=fm.get("name", ""),
                description=fm.get("description", ""),
            )
            skill = skills.get(key)
            if skill is None:
                skill = Skill(name=key, description=fm.get("description", ""), frontmatter=fm,
                              body=body, skill_md=skill_md,
                              body_line_offset=text.count("\n", 0, len(text) - len(body)))
                skill.problems.extend(_frontmatter_problems(entry.name, fm, text, duplicate_name))
                skills[key] = skill
            skill.installs.append(install)
    return skills


def _mapping_lines(head: str) -> Iterator[tuple[int, str]]:
    """Exclude continuations of quoted values and flow collections from the lint."""
    quote = None
    depth = 0
    block = False
    pending_indent = None
    pending_property = False
    item_pattern = re.compile(r"-(?:[ \t]+|\r?$)")
    for number, line in enumerate(head.split("\n")):
        if block and (not line.strip() or line.startswith((" ", "\t"))):
            continue
        block = False
        i = 0
        if not quote and not depth:
            yield number, line
            stripped = line.lstrip(" \t")
            if not stripped.strip() or stripped.startswith("#"):
                continue
            indent = len(line) - len(stripped)
            item = item_pattern.match(line, indent)
            pending = pending_indent is not None and (
                indent > pending_indent or (indent == pending_indent and (item or pending_property))
            )
            pending_indent = None
            pending_property = False
            # Only start scanning at a value, never mid-plain-scalar (Don't, [etc]).
            i = indent
            # A standalone dash introduces a node on a later line. Compact
            # nested sequences may have several indicators before the node.
            # The last indicator establishes the indentation of that node.
            indicator = item
            while indicator:
                indent = i
                i = indicator.end()
                indicator = item_pattern.match(line, i)
            # A flow or quoted node can contain a colon before its closing
            # delimiter. It is a value, not a new block mapping key.
            field = re.match(
                r"""(?:"(?:[^"\\]|\\.)*"|'(?:[^']|'')*')[ \t]*:(?:[ \t]+|\r?$)""",
                line[i:],
            )
            if not field and not ((pending or item) and line[i:].startswith(('"', "'", "[", "{", "!", "&"))):
                field = re.match(r"[^# \t][^:]*:(?:[ \t]+|\r?$)", line[i:])
            if field:
                i += field.end()
            elif not (pending or item):
                continue

            # YAML permits one tag and one anchor before a node. A property
            # alone on a line can also introduce a value on the next line.
            property_start = i
            for _ in range(2):
                prop = re.match(r"[!&]\S+(?:[ \t]+|\r?$)", line[i:])
                if not prop:
                    break
                i += prop.end()
            if not line[i:].strip() or line[i:].startswith("#"):
                pending_indent = indent
                # A property on its own continuation line is not a new
                # mapping key or sequence item. Its node can start at that
                # same indentation; an empty key or dash cannot.
                pending_property = i > property_start and not (field or item)
                continue
            block = line.startswith(("|", ">"), i)
        start = True
        while i < len(line):
            ch = line[i]
            if quote:
                if quote == '"' and ch == "\\":
                    i += 2
                    continue
                if ch == quote:
                    if ch == "'" and line.startswith("''", i):
                        i += 2
                        continue
                    quote = None
                    start = False
            elif ch == "#" and (not i or line[i - 1] in " \t"):
                break
            elif start and ch in "\"'":
                quote = ch
            elif ch in "[{" and (start or depth):
                depth += 1
                start = True
            elif not depth:
                break
            elif ch in "]}":
                depth -= 1
                start = False
            elif ch not in " \t":
                start = ch in ",:"
            i += 1


def _description_has_mapping_separator(head: str) -> bool:
    """Inspect the raw top-level value before quotes and block style are lost."""
    for _, line in _mapping_lines(head):
        match = re.match(r"description[ \t]*:[ \t]+(.*)", line)
        if not match:
            continue
        value = match[1].removesuffix("\r")
        if not value or value[0] in "\"'|>#!&*[{":
            continue
        # Only ASCII blanks separate YAML comments and mapping values.
        plain = re.split(r"[ \t]#", value, maxsplit=1)[0]
        if re.search(r":(?:[ \t]|$)", plain):
            return True
    return False


def _frontmatter_problems(
    dirname: str, fm: dict[str, str], text: str, duplicate_name: bool,
) -> list[tuple[str, dict]]:
    """Checks from the agentskills.io SKILL.md spec."""
    opening = FRONTMATTER_DELIMITER.match(text)
    if opening is None:
        return [("fm_missing", {})]
    closing = FRONTMATTER_DELIMITER.search(text, opening.end())
    out = []
    if closing and _description_has_mapping_separator(text[opening.end():closing.start()]):
        out.append(("fm_description_colon", {}))
    if not fm.get("description", "").strip():
        out.append(("fm_no_description", {}))
    elif len(fm["description"]) > 1024:
        out.append(("fm_description_long", {"n": len(fm["description"])}))
    name = fm.get("name", "")
    if duplicate_name:
        out.append(("fm_duplicate_name", {}))
    elif not name.strip():
        # Do not diagnose fields in an unterminated block.
        if closing is not None:
            out.append(("fm_no_name", {}))
    else:
        if name != dirname:
            out.append(("fm_name_mismatch", {"name": name, "dir": dirname}))
        if len(name) > 64:
            out.append(("fm_name_long", {}))
    return out
