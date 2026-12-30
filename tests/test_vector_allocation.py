import math
import tracemalloc
from collections import Counter

from skill_checkup.text import Corpus


def old_weigh(corpus, counts):
    vec = {t: (1 + math.log(c)) * corpus.idf.get(t, 0.0) for t, c in counts.items()}
    norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
    return {t: v / norm for t, v in vec.items() if v}


def test_weighted_vector_order_and_zero_terms_are_exact():
    corpus = Corpus({"a": "alpha beta beta gamma", "b": "beta delta"})
    for counts in [Counter(), Counter({"unknown": 3}),
                   Counter({"gamma": 3, "unknown": 2, "alpha": 1, "beta": 5})]:
        assert list(corpus._weigh(counts).items()) == list(old_weigh(corpus, counts).items())
    assert list(corpus.vector("alpha unknown beta beta").items()) == list(
        old_weigh(corpus, Counter({"alpha": 1, "beta": 2})).items())


def test_weighted_vector_avoids_second_dictionary():
    n = 4096
    corpus = Corpus({"a": " ".join(f"term{i}" for i in range(n))})
    counts = Counter({f"term{i}": 1 + i % 3 for i in range(n)})
    expected = old_weigh(corpus, counts)
    def peak(fn):
        tracemalloc.start()
        try:
            out = fn(corpus, counts)
            result = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        assert list(out.items()) == list(expected.items())
        return result
    baseline = peak(old_weigh)
    actual = peak(lambda c, x: c._weigh(x))
    print(f"reference peak {baseline}, implementation peak {actual}")
    assert actual <= baseline * 0.75
