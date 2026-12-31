"""An installed SKILL.md can survive without any of its bundled files."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from skill_checkup import broken, inventory

HEADER = "---\nname: demo\ndescription: Inspect receipts\n---\n"
SCRIPT = "${CLAUDE_SKILL_DIR}/scripts/check-deps.mjs"


@pytest.mark.parametrize("state", ["missing-directory", "missing-file", "complete"])
@pytest.mark.parametrize("lang", ["en", "zh"])
def test_installed_script_report(tmp_path, state, lang):
    folder = tmp_path / ".claude" / "skills" / "demo"
    folder.mkdir(parents=True)
    script = folder / "scripts" / "check-deps.mjs"
    if state != "missing-directory":
        script.parent.mkdir()
    if state == "complete":
        script.touch()
    (folder / "SKILL.md").write_text(HEADER + f'```bash\nnode "{SCRIPT}"\n```\nRead `{SCRIPT}`.\n')
    subprocess.run(
        [sys.executable, "-B", "-m", "skill_checkup", "--lang", lang, "--no-claude", "--no-codex",
         "--out", "report.md", "--json", "report.json"],
        cwd=tmp_path, check=True, capture_output=True,
        env={"HOME": str(tmp_path), "CODEX_HOME": str(tmp_path / ".codex"),
             "PYTHONPATH": str(Path(__file__).resolve().parents[1])},
    )
    report = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    missing = [f for f in report["findings"] if f["code"] == "ref_missing"]
    count = int(state != "complete")
    assert missing == [{"skill": "demo", "kind": "dead-path", "code": "ref_missing"}] * count
    markdown = (tmp_path / "report.md").read_text(encoding="utf-8")
    assert markdown.count(SCRIPT) == count
    marker = "line 6 references" if lang == "en" else "第 6 行引用的"
    assert markdown.count(f"{marker} `{SCRIPT}`") == count


def test_static_skill_reads_only(tmp_path):
    folder = tmp_path / "demo"
    folder.mkdir()
    (folder / "scripts").mkdir()
    (folder / "linked").symlink_to(tmp_path, target_is_directory=True)
    (folder / "loop").symlink_to("loop")
    body = """Read `${CLAUDE_SKILL_DIR}/scripts/run.py`.
Read `scripts/run.py`.
Read `${CLAUDE_SKILL_DIR}/assets/template.txt`.
Read `${CLAUDE_SKILL_DIR}/references/errors.md`.
Read `templates/project.md`.
Write `${CLAUDE_SKILL_DIR}/draft.txt`.
Read `${CLAUDE_SKILL_DIR}/draft.txt`.
tool --out "${CLAUDE_SKILL_DIR}/out.txt"
echo ok > "${CLAUDE_SKILL_DIR}/result.txt"
touch "${CLAUDE_SKILL_DIR}/generated.txt"
Read `${CLAUDE_SKILL_DIR}/generated.txt`.
Read `${CLAUDE_SKILL_DIR}/out.txt`.
Read `${CLAUDE_SKILL_DIR}/result.txt`.
node "${CLAUDE_SKILL_DIR}/scripts/${name}.js"
node "${CLAUDE_SKILL_DIR}/scripts/run.js"$suffix
node "${CLAUDE_SKILL_DIR}/scripts/*.js"
node "${OTHER}/scripts/other.js"
Read `${CLAUDE_SKILL_DIR}/../other.md`.
Read `${CLAUDE_SKILL_DIR}/linked/absent.md`.
Read `${CLAUDE_SKILL_DIR}/loop/absent.md`.
"""
    (folder / "SKILL.md").write_text(HEADER + body)
    roots = [inventory.Root("test", tmp_path, frozenset({"claude"}))]
    refs = [f.params for f in broken.check(inventory.discover(roots), roots) if f.code == "ref_missing"]
    assert refs == [
        {"line": 5, "path": "${CLAUDE_SKILL_DIR}/scripts/run.py"},
        {"line": 7, "path": "${CLAUDE_SKILL_DIR}/assets/template.txt"},
        {"line": 8, "path": "${CLAUDE_SKILL_DIR}/references/errors.md"},
    ]


def test_sentence_punctuation_and_duplicate_paths(tmp_path):
    folder = tmp_path / "demo"
    (folder / "scripts").mkdir(parents=True)
    (folder / "scripts" / "present.py").touch()
    body = """Read ${CLAUDE_SKILL_DIR}/scripts/present.py.
Read ${CLAUDE_SKILL_DIR}/scripts/absent.py.
Read scripts/absent.py.
Read `${CLAUDE_SKILL_DIR}/scripts/absent.py`.
读取 ${CLAUDE_SKILL_DIR}/scripts/present.py。
读取 ${CLAUDE_SKILL_DIR}/scripts/other.py。
"""
    (folder / "SKILL.md").write_text(HEADER + body, encoding="utf-8")
    roots = [inventory.Root("test", tmp_path, frozenset({"claude"}))]
    refs = [f.params for f in broken.check(inventory.discover(roots), roots) if f.code == "ref_missing"]
    assert refs == [
        {"line": 6, "path": "${CLAUDE_SKILL_DIR}/scripts/absent.py"},
        {"line": 10, "path": "${CLAUDE_SKILL_DIR}/scripts/other.py"},
    ]
