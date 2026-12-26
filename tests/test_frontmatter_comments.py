from skill_checkup.inventory import Root, discover, parse_frontmatter


def test_valid_comments_do_not_change_skill_identity_or_description(tmp_path):
    folder = tmp_path / "receipt-sorter"
    folder.mkdir()
    (folder / "SKILL.md").write_text(
        '---\nname: receipt-sorter # canonical name\ndescription: "Sort receipts # by date" # maintainers only\n---\nBody\n',
        encoding="utf-8",
    )
    skill = discover([Root("synthetic", tmp_path, frozenset({"claude"}))])["receipt-sorter"]
    assert skill.installs[0].declared_name == "receipt-sorter"
    assert skill.description == "Sort receipts # by date"
    assert not skill.problems


def test_plain_scalar_and_block_header_comments():
    fm, body = parse_frontmatter(
        "---\nname: demo # comment\ndescription: >- # explanation\n  Read https://example.test/#anchor\n  Sort receipts\n---\nBody"
    )
    assert fm == {"name": "demo", "description": "Read https://example.test/#anchor Sort receipts"}
    assert body == "Body"


def test_quoted_hash_and_non_comment_hash_preserved():
    fm, _ = parse_frontmatter(
        "---\nname: demo\ndescription: 'It''s # text' # note\nurl: https://example.test/#anchor\nplain: it's # comment\n---\n"
    )
    assert fm["description"] == "It''s # text"
    assert fm["url"] == "https://example.test/#anchor"
    assert fm["plain"] == "it's"
