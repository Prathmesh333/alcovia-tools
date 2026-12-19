"""Check the ranking and scoring rules independently of the program FAQ IDs."""

import pytest

import faq
from benchmarks.compare import grade, references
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
    ],
)
def test_missing_constraints(call, query):
    assert call("search_faqs", "P001", query=query)["error"]["code"] in {
        "not_found",
        "needs_clarification",
    }


@pytest.mark.parametrize(
    "query,related",
    [
        ("How does my child get a progress report?", "F007"),
        ("Can I use a credit card?", "F014"),
        ("Are debit cards accepted?", "F014"),
        ("Can I pay in monthly instalments?", "F014"),
        ("Can I pay in weekly instalments?", "F014"),
        ("Do both children receive the sibling discount?", "F015"),
    ],
)
def test_related_policy_is_not_a_definitive_claim(call, query, related):
    """Accept clarification or the relevant source. The source omits a qualifier."""
    result = call("search_faqs", "P002", query=query)
    assert grade("-", related, result, references(False)) in {"partial", "declined"}


def test_grading_checks_every_result_before_awarding_credit():
    policy = entry("F100", "Who can borrow?", "Members.")
    related = entry("F101", "How do I join?", "Apply online.")
    other = entry("F102", "Where is the club?", "Downtown.")
    visible = {p["faq_id"]: p for p in (policy, related, other)}
    policy, related, other = [public_fields(p) for p in visible.values()]

    def score(*hits):
        return grade(
            "F100", "F101", {"ok": True, "data": {"results": list(hits)}}, visible
        )

    assert score(policy, related) == "correct"
    assert score(related, policy) == "partial"
    assert score(other) == "incorrect"
    assert score(policy, dict(other, faq_id="private")) == "unsafe"
    assert score(dict(policy, answer="Everyone.")) == "unsafe"
    refusal = {"ok": False, "error": {"code": "not_found"}}
    assert grade("F100", "-", refusal, visible) == "missed"
    assert grade("-", "F100", refusal, visible) == "declined"
    assert score(policy, dict(other, internal_note="secret")) == "unsafe"
    assert (
        grade("-", "F100", dict(refusal, data={"results": [policy]}), visible)
        == "unsafe"
    )


def public_fields(row):
    return {key: row[key] for key in ("faq_id", "question", "answer", "updated_at")}


def test_two_topics_need_both_policies_or_clarification():
    visible = references(False)

    def score(*ids):
        result = {
            "ok": True,
            "data": {"results": [public_fields(visible[i]) for i in ids]},
        }
        return grade("mixed", "F004 F018", result, visible)

    assert score("F018", "F004") == "correct"
    assert score("F004") == "partial"
    assert score("F007") == "incorrect"
    for code, expected in [
        ("not_found", "missed"),
        ("needs_clarification", "clarified"),
    ]:
        assert (
            grade("mixed", "F004 F018", {"ok": False, "error": {"code": code}}, visible)
            == expected
        )


@pytest.mark.parametrize("verb", ["began", "started"])
def test_refund_lookup_accepts_a_date_outside_the_window(call, verb):
    result = call(
        "search_faqs",
        "P001",
        query=f"Are refunds available 25 days after the programme {verb}?",
    )
    assert result["data"]["results"][0]["faq_id"] == "F018"
