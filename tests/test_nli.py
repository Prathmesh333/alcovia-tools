"""Test NLI decisions with fixed scores and no model download."""

from dataclasses import replace
from types import SimpleNamespace

import pytest
from conftest import read

import faq
from contract import Problem


@pytest.mark.parametrize("score,expected", [(0.87, None), (0.92, "F010")])
def test_model_threshold(monkeypatch, score, expected):
    monkeypatch.setenv("FAQ_MODE", "lexical")
    index = faq.current(read("faqs"), False)
    policy = index.policies["can i change my mentor"]
    calls = []

    def predict(candidate, claim):
        calls.append((candidate, claim))
        return score

    vectors = SimpleNamespace(
        mode="nli",
        shortlist=lambda q: [(policy, 0.8)],
        verifier=SimpleNamespace(score=predict),
    )
    index = replace(index, vectors=vectors)
    query = "Can I ask for a different mentor instead?"
    if expected:
        assert faq.search(index, query)["results"][0]["faq_id"] == expected
    else:
        with pytest.raises(Problem) as error:
            faq.search(index, query)
        assert error.value.code == "not_found"
    assert calls == [(policy, "I can ask for a different mentor instead.")]


def test_relevance_does_not_prove_temporary_placement(monkeypatch):
    monkeypatch.setenv("FAQ_MODE", "lexical")
    index = faq.current(read("faqs"), False)
    policy = index.policies["can i change my mentor"]
    assert policy.row["faq_id"] == "F010"
    assert faq.preserves_duration(policy, "how long does a change take")
    assert not faq.preserves_duration(policy, "can i get a new mentor for two weeks")
