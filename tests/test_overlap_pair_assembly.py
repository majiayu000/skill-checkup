"""Overlap reporting need not rescan unrelated similarity edges for each cluster."""
from pathlib import Path

from skill_checkup import overlap
from skill_checkup.inventory import Skill


def test_overlap_reports_only_cluster_pairs(monkeypatch):
    class CountingKey(frozenset):
        subset_checks = 0

        def __le__(self, other):
            CountingKey.subset_checks += 1
            return super().__le__(other)

    monkeypatch.setattr(overlap, "frozenset", CountingKey, raising=False)
    skills = {}
    for i in range(24):
        for j in range(2):
            name = f"work{i}-{j}"
            desc = f"topic{i} dataset{i} method{i} output{i} workflow{i}"
            skills[name] = Skill(name, desc, {}, "", Path("SKILL.md"))
    clusters = overlap.find(skills)
    assert len(clusters) == 24
    assert all(len(c.pairs) == 1 for c in clusters)
    assert all(a == c.members[0] and b == c.members[1] for c in clusters
               for a, b, *_ in c.pairs)
    assert CountingKey.subset_checks == 0


def test_overlap_tied_pair_order_follows_corpus_order():
    skills = {
        name: Skill(name, "organize weekly project decisions meeting highlights", {}, "", Path("SKILL.md"))
        for name in ("zeta", "alpha", "omega")
    }
    clusters = overlap.find(skills)
    assert len(clusters) == 1
    assert clusters[0].members == ["alpha", "omega", "zeta"]
    pairs = clusters[0].pairs
    assert len({p[2] for p in pairs}) == 1
    assert [(a, b) for a, b, *_ in pairs] == [
        ("zeta", "alpha"), ("zeta", "omega"), ("alpha", "omega"),
    ]
