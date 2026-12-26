"""Different physical assets must not compare equal before hashing."""

from pathlib import Path

import pytest

from skill_checkup import broken, inventory


def _skill(root):
    folder = root / "sample"
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text("---\nname: sample\ndescription: synthetic sample\n---\n")
    return folder


@pytest.mark.parametrize("left_assets,right_assets", [
    ({"a": b"bc"}, {"ab": b"c"}),
    ({"a": b"x", "b": b"y"}, {"a": b"xby"}),
    ({"文": "档".encode()}, {"文档": b""}),
])
def test_distinguishes_asset_boundaries(tmp_path, left_assets, right_assets):
    left, right = _skill(tmp_path / "left"), _skill(tmp_path / "right")
    for folder, assets in [(left, left_assets), (right, right_assets)]:
        for name, content in assets.items():
            (folder / name).write_bytes(content)
    roots = [inventory.Root("claude", left.parent, frozenset({"claude"})),
             inventory.Root("agents", right.parent, frozenset({"codex"}))]
    found = inventory.discover(roots)
    assert found["sample"].diverged
    assert any(f.kind == "diverged" and f.skill == "sample" for f in broken.check(found, roots))


def test_unreadable_asset_does_not_match_literal_marker(tmp_path, monkeypatch):
    left, right = _skill(tmp_path / "left"), _skill(tmp_path / "right")
    unavailable = left / "asset"
    unavailable.write_bytes(b"ignored")
    (right / "asset").write_bytes(b"<unreadable>")
    read_bytes = Path.read_bytes

    def read(path):
        if path == unavailable:
            raise PermissionError("synthetic")
        return read_bytes(path)

    monkeypatch.setattr(Path, "read_bytes", read)
    assert inventory.dir_digest(left) != inventory.dir_digest(right)


def test_equal_assets_stay_equal_regardless_of_root_and_creation_order(tmp_path):
    left, right = _skill(tmp_path / "left"), _skill(tmp_path / "right")
    for folder, names in [(left, ["empty", "binary"]), (right, ["binary", "empty"])]:
        for name in names:
            (folder / name).write_bytes(b"" if name == "empty" else b"\0\xff")
    (left / "noise.pyc").write_bytes(b"ignored")
    (right / ".DS_Store").write_bytes(b"ignored")
    (right / "node_modules").mkdir()
    (right / "node_modules" / "noise").write_bytes(b"ignored")
    linked = tmp_path / "linked"
    linked.symlink_to(left, target_is_directory=True)
    assert inventory.dir_digest(left) == inventory.dir_digest(right) == inventory.dir_digest(linked)
    assert len(inventory.dir_digest(left)) == 16
