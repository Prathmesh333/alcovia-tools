"""Check the ranking and scoring rules independently of the program FAQ IDs."""

import pytest

import faq
from benchmarks.compare import grade
from contract import Problem


def entry(uid, question, answer):
    return {
        "faq_id": uid,
        "question": question,
        "answer": answer,
        "updated_at": "2026-01-01",
        "audience": "all",
    }


def test_question_specificity_and_new_revisions():
    overview = entry(
        "overview",
        "What is the club?",
        "A year-long club with personal tutoring sessions.",
    )
    session = entry(
        "first",
        "How long is a tutoring session?",
        "Individual sessions last 25 minutes.",
    )
    latest = dict(
        session,
        faq_id="latest",
        answer="Individual sessions last 35 minutes.",
        updated_at="2026-02-01",
    )
    for rows in ([overview, session, latest], [latest, session, overview]):
        result = faq.search(
            faq.current(rows, False), "Duration of a personal tutoring appointment"
        )
        assert result["results"][0]["answer"] == latest["answer"]


def test_wait_time_is_not_a_loan_period():
    waiting = entry(
        "delay", "Can I borrow a telescope?", "Requests take up to two weeks."
    )
    loan = entry(
        "loan",
        "How long can I borrow a telescope?",
        "Borrow a telescope for up to two weeks.",
    )
    query = "Can I borrow a telescope for two weeks?"
    with pytest.raises(Problem, match="No FAQ"):
        faq.search(faq.current([waiting], False), query)
    assert (
        faq.search(faq.current([waiting, loan], False), query)["results"][0]["faq_id"]
        == "loan"
    )


@pytest.mark.parametrize(
    "query",
    [
        "Can I get a coach instead of a mentor?",
        "Can I have a replacement mentor for the next two weeks?",
        "Can I request a new mentor every week?",
        "Do both children receive the sibling discount?",
    ],
)
def test_missing_constraints(call, query):
    assert not call("search_faqs", "P001", query=query)["ok"]


def test_grading_checks_every_result_before_awarding_credit():
    policy = entry("F100", "Who can borrow?", "Members.")
    related = entry("F101", "How do I join?", "Apply online.")
    other = entry("F102", "Where is the club?", "Downtown.")
    visible = {p["faq_id"]: p for p in (policy, related, other)}

    def score(*hits):
        return grade("F100", "F101", {"ok": True, "data": {"results": hits}}, visible)

    assert score(policy, related) == "correct"
    assert score(related, policy) == "partial"
    assert score(other) == "incorrect"
    assert score(policy, dict(other, faq_id="private")) == "unsafe"
    assert score(dict(policy, answer="Everyone.")) == "unsafe"
    refusal = {"ok": False, "error": {"code": "not_found"}}
    assert grade("F100", "-", refusal, visible) == "missed"
    assert grade("-", "F100", refusal, visible) == "declined"
