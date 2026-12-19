"""Exercise the parallel ranker without requiring model weights for unit tests."""

from dataclasses import replace
from threading import Event
from types import SimpleNamespace

from conftest import read

import faq


def test_parallel_ranking_and_recovery(monkeypatch):
    monkeypatch.setenv("FAQ_MODE", "lexical")
    index = faq.current(read("faqs"), False)
    policy = index.policies["where can i download the app"]
    started, release = Event(), Event()
    lexical = faq.lexical

    def rank(query):
        started.set()
        assert release.wait(5)
        return [(0.9, policy)]

    def check_overlap(index, key):
        assert started.wait(5)
        release.set()
        return lexical(index, key)

    monkeypatch.setattr(faq, "lexical", check_overlap)
    index = replace(index, vectors=SimpleNamespace(rank=rank))
    result = faq.search(index, "Where can I find the link for the app?")
    assert result["results"][0]["faq_id"] == policy.row["faq_id"]


def test_reject_low_confidence_and_missing_detail(monkeypatch):
    monkeypatch.setenv("FAQ_MODE", "lexical")
    index = faq.current(read("faqs"), False)
    policy = index.policies["can i change my mentor"]
    assert faq.recover("change mentor", [(0.1, policy)]) is None
    assert faq.recover("change mentor", [(0.9, policy), (0.89, policy)]) is None
    assert faq.recover("change mentor for two weeks", [(1, policy)]) is None
    assert faq.recover("change mentor email", [(1, policy)]) is None


def test_vectors_see_only_current_public_rows(monkeypatch):
    import sys

    monkeypatch.setitem(sys.modules, "semantic", SimpleNamespace(VectorIndex=tuple))
    monkeypatch.setenv("FAQ_MODE", "parallel")
    index = faq.current(read("faqs"), False)
    assert all(p.row["audience"] == "all" for p in index.vectors)
    assert len(index.vectors) == 20
    assert {p.row["faq_id"] for p in index.vectors}.isdisjoint({"F002", "F003"})
