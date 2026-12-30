"""Bound rank's retained score candidates without changing stable result ordering."""
import tracemalloc

import pytest

from skill_checkup.text import Corpus


def sorted_rank(corpus, text, top):
    vector = corpus.vector(text)
    if not vector:
        return []
    scores = ((k, corpus.cosine(vector, corpus.vecs[k])) for k in corpus.keys)
    return sorted((s for s in scores if s[1] > 0), key=lambda s: -s[1])[:top]


@pytest.mark.parametrize("top", [-3, -1, 0, 1, 2, 3, 8, 100])
@pytest.mark.parametrize("query", ["planning", "planning rollback", "无关短语", "规划", ""])
def test_rank_exact_scores_and_stable_ties(top, query):
    corpus = Corpus({
        "third": "planning rollback",
        "second": "planning rollback",
        "first": "planning",
        "other": "garden",
        "zh": "规划计划",
        "last": "planning rollback",
    })
    assert corpus.rank(query, top) == sorted_rank(corpus, query, top)


def test_rank_does_not_retain_all_matching_candidates():
    corpus = Corpus({f"skill-{i}": "planning rollback" for i in range(12000)})
    query = "planning rollback"
    expected = sorted_rank(corpus, query, 3)
    # Warm both paths so allocator/cold caches cannot dominate the comparison.
    corpus.rank(query, 3)
    tracemalloc.start()
    try:
        actual = corpus.rank(query, 3)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert actual == expected
    assert peak < 65536, f"top-3 query retained {peak} traced bytes"
