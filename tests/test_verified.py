"""Exercise the decision after retrieval without downloading model files."""

from dataclasses import replace
from types import SimpleNamespace

import pytest

import faq
from contract import Problem


def index_for(monkeypatch, *scores):
    monkeypatch.setenv("FAQ_MODE", "lexical")
    rows = [
        {
            "faq_id": str(i),
            "question": f"Can I change my mentor {i}?",
            "answer": "Ask the coordinator.",
            "audience": "all",
            "updated_at": "2026-01-01",
        }
        for i in range(len(scores))
    ]
    index = faq.current(rows, False)
    pairs = list(zip(index.policies.values(), scores))
    vectors = SimpleNamespace(mode="verified", shortlist=lambda query: pairs)
    return replace(index, vectors=vectors)


def test_only_supported_candidate_wins(monkeypatch):
    index = index_for(monkeypatch, 0.95, 0.72)
    result = faq.search(index, "Can I request a replacement mentor 1?")
    assert result["results"][0]["faq_id"] == "1"


@pytest.mark.parametrize("extra", ["overseas", "within 24 hours", "for free"])
def test_high_similarity_cannot_supply_a_missing_detail(monkeypatch, extra):
    index = index_for(monkeypatch, 0.99)
    with pytest.raises(Problem) as error:
        faq.search(index, "Can I request a replacement mentor " + extra + "?")
    assert error.value.code == "not_found"


@pytest.mark.parametrize(
    "scores,code",
    [
        ((0.50,), "not_found"),
        ((0.89, 0.88), "needs_clarification"),
    ],
)
def test_weak_or_ambiguous_candidates(monkeypatch, scores, code):
    with pytest.raises(Problem) as error:
        faq.search(
            index_for(monkeypatch, *scores), "Can I request a replacement mentor?"
        )
    assert error.value.code == code


@pytest.mark.parametrize(
    "query",
    [
        "Can I request a new mentor every week?",
        "Can I request a replacement mentor every two weeks?",
        "Can I request a private roadmap?",
        "How long is a group mentoring session?",
        "Can a cousin get a sibling discount?",
    ],
)
def test_specific_claim_needs_evidence(monkeypatch, query):
    from conftest import read

    monkeypatch.setenv("FAQ_MODE", "lexical")
    index = faq.current(read("faqs"), False)
    # Even a perfect similarity score must not authorize unsupported details.
    for policy in index.policies.values():
        candidate = SimpleNamespace(
            mode="verified", shortlist=lambda _, p=policy: [(p, 1.0)]
        )
        with pytest.raises(Problem) as error:
            faq.search(replace(index, vectors=candidate), query)
        assert error.value.code == "not_found"
