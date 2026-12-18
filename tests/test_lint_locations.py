"""Lint links should point to actual SKILL.md lines, not body-relative lines."""
from unittest.mock import patch

import pytest

from skill_checkup import broken, inventory
from skill_checkup.config import Config
from skill_checkup.i18n import T


@pytest.mark.parametrize("header", [
    "---\nname: sample\ndescription: A demo\n---\n",
    "---\r\nname: sample\r\ndescription: >\r\n  A long\r\n  description\r\n---\r\n\r\n\r\n",
    "",  # no frontmatter: first line of the body is the first line of the file
])
def test_lint_lines_match_skill_file(tmp_path, header):
    folder = tmp_path / "sample"
    (folder / "scripts").mkdir(parents=True)
    old = tmp_path / "old"
    old.mkdir()
    (old / "exists").touch()
    text = header + (
        "Read `scripts/absent.py`.\n"
        "Read `~/old/exists`.\n"
        "```bash\nunknown-lint-command --version\n```\n"
    )
    (folder / "SKILL.md").write_bytes(text.encode())
    roots = [inventory.Root("test", tmp_path, frozenset({"claude"}))]
    with patch.object(broken, "HOME", tmp_path), patch.object(broken.shutil, "which", return_value=None):
        findings = broken.check(inventory.discover(roots), roots, Config(deprecated_roots=[old]))
    by_code = {f.code: f for f in findings}
    for code, marker in [("ref_missing", "scripts/absent.py"), ("ref_deprecated", "~/old/exists"),
                         ("tool_missing", "unknown-lint-command")]:
        line = next(i for i, row in enumerate(text.splitlines(), 1) if marker in row)
        assert by_code[code].params["line"] == line
        assert f"line {line} " in by_code[code].detail(T("en"))
        assert f"第 {line} 行" in by_code[code].detail(T("zh"))
