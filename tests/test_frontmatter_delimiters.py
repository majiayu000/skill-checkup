from skill_checkup.inventory import Root, discover, parse_frontmatter


def test_inventory_does_not_treat_a_non_delimiter_as_frontmatter_end(tmp_path):
    skill_dir = tmp_path / "chart"
    skill_dir.mkdir()
    (skill_dir / "SKILL.md").write_text(
        "---\nname: chart\n---draft: yes\ndescription: Draw charts\n---\nBody",
        encoding="utf-8",
    )
    skill = discover([Root("synthetic", tmp_path, frozenset({"claude"}))])["chart"]
    assert skill.description == "Draw charts"
    assert skill.body == "Body"
    assert not skill.problems


def test_horizontal_rule_prefix_does_not_start_frontmatter():
    text = "----\nname: prose\ndescription: Ordinary Markdown\n---\nBody"
    assert parse_frontmatter(text) == ({}, text)


def test_frontmatter_accepts_crlf_and_delimiter_whitespace():
    text = "--- \r\nname: chart\r\ndescription: Draw charts\r\n---\t\r\n\r\nBody\r\n"
    assert parse_frontmatter(text) == ({"name": "chart", "description": "Draw charts"}, "Body\r\n")


def test_frontmatter_requires_closing_delimiter():
    text = "---\nname: chart\ndescription: Draw charts\n---not-a-delimiter"
    assert parse_frontmatter(text) == ({}, text)
