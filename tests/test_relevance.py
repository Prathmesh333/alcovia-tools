"""Check relevance and evidence separately from the model's learned scores."""

from conftest import read

import faq


def test_proposed_value_can_disagree_with_policy(monkeypatch):
    monkeypatch.setenv("FAQ_MODE", "lexical")
    index = faq.current(read("faqs"), False)
    policy = index.policies["how do i reschedule a session"]
    ranked = [(6, 0.7, policy)]
    assert (
        faq.relevance("is nine hours of notice enough to reschedule", ranked) == policy
    )
    assert faq.relevance("can i reschedule by fax", ranked) is None
    assert faq.relevance("can i reschedule by email", ranked) is None
    assert faq.relevance("reschedule", ranked + [(5, 0.6, policy)]) is None


def test_processing_time_is_distinct_from_eligibility(monkeypatch):
    monkeypatch.setenv("FAQ_MODE", "lexical")
    index = faq.current(read("faqs"), False)
    policy = index.policies["what is the refund policy"]
    assert faq.relevance("how long does a refund take", [(9, 0.95, policy)]) is None
