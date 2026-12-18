import pytest
from conftest import read


def test_every_question_by_audience(call):
    for row in read("faqs"):
        for caller in ("P001", "ST001", "C01"):
            result = call("search_faqs", caller, query=row["question"])
            if row["audience"] == "internal" and caller != "C01":
                assert result["error"]["code"] == "not_found"
                continue
            expected = {"F002": "F017", "F003": "F018"}.get(
                row["faq_id"], row["faq_id"]
            )
            assert [r["faq_id"] for r in result["data"]["results"]] == [expected]


@pytest.mark.parametrize(
    "query,expected",
    [
        ("money back", "F018"),
        ("how can I pay the programme fees", "F014"),
        ("sibling fee discount", "F015"),
        ("move my appointment", "F017"),
        ("missed session", "F005"),
        ("mentor session length", "F004"),
        ("talk to my coach", "F006"),
        ("parent progress reports", "F007"),
        ("install app", "F008"),
        ("workshop timings", "F009"),
        ("switch my mentor", "F010"),
        ("pause my program", "F011"),
        ("milestones", "F012"),
        ("track progress", "F013"),
        ("pay by UPI", "F014"),
        ("second child discount", "F015"),
        ("winter holidays", "F016"),
        ("protect my data", "F019"),
        ("renewal discount", "F020"),
        ("escalation SLA", "F021"),
        ("whatsapp support hours", "F022"),
        ("certificates", "F023"),
        ("college admissions", "F024"),
        ("what is Alcovia", "F001"),
    ],
)
def test_policy_paraphrases(call, query, expected):
    assert (
        call("search_faqs", "C01", query=query)["data"]["results"][0]["faq_id"]
        == expected
    )


@pytest.mark.parametrize(
    "query",
    [
        "weather tomorrow",
        "renewal discount",
        "escalation SLA",
        "mentor session",
        "session price",
        "who is my coach",
        "program cost",
        "workshop price",
        "payment processing for a refund",
        "college scholarships",
        "contact the founder",
        "how long does a refund take",
        "support for college fees",
        "university tuition",
    ],
)
def test_no_unsupported_answer(call, query):
    assert not call("search_faqs", "P001", query=query)["ok"]


def test_ambiguous_topics_need_clarification(call):
    result = call("search_faqs", "ST001", query="refund or reschedule")
    assert result["error"]["code"] == "needs_clarification"


@pytest.mark.parametrize(
    "caller,query,expected",
    [
        ("P004", "Do I pay less for my second child?", "F015"),
        ("ST003", "Can I take a break for exams?", "F011"),
        ("P002", "Can I use a credit card?", "F014"),
        ("ST003", "Is there a summer break?", None),
        ("P001", "What is the deadline for university applications?", None),
        ("P001", "Is it cheaper for siblings?", "F015"),
        ("ST002", "Can I take time off for travel?", "F011"),
        ("P002", "Are debit cards accepted?", "F014"),
        ("ST003", "When is winter vacation?", "F016"),
        ("ST003", "Is there a spring holiday?", None),
        ("P001", "When are college applications due?", None),
        ("P001", "Can I pay by gift card?", None),
    ],
)
def test_policy_details(call, caller, query, expected):
    result = call("search_faqs", caller, query=query)
    if expected is None:
        assert result["error"]["code"] == "not_found", result
    else:
        assert result["ok"], result
        assert [r["faq_id"] for r in result["data"]["results"]] == [expected]


def test_new_policy_can_supply_a_missing_detail():
    import faq

    row = {
        "faq_id": "example",
        "question": "When do college applications close?",
        "answer": "The application deadline is May 1.",
        "updated_at": "2026-12-01",
        "audience": "all",
    }
    index = faq.current([*read("faqs"), row], coach=False)
    result = faq.search(index, "What is the deadline for university applications?")
    assert result["results"][0]["answer"] == row["answer"]


@pytest.mark.parametrize(
    "query, expected",
    [
        ("What ages can join Alcovia?", "F001"),
        ("Is net banking accepted?", "F014"),
        ("Does the programme include a portfolio at completion?", "F023"),
        ("Can I pay with cryptocurrency?", None),
        ("How many seats are available in a workshop?", None),
        ("Can parents edit roadmap milestones?", None),
        ("Are workshop recordings available?", None),
        ("Can I reschedule a session by email?", None),
        ("How do I replace a lost certificate?", None),
        ("Can I pay in monthly instalments?", None),
    ],
)
def test_answer_must_cover_the_requested_detail(call, query, expected):
    response = call("search_faqs", "P011", query=query)
    if expected is None:
        assert response["error"]["code"] == "not_found", response
    else:
        assert response["data"]["results"][0]["faq_id"] == expected


def test_answer_only_terms_follow_visibility_and_revisions():
    import faq
    from contract import Problem

    original = dict(
        read("faqs")[0],
        question="What equipment can I borrow?",
        answer="Telescopes are available.",
        updated_at="2025-01-01",
    )
    current = dict(
        original, answer="Binoculars are available.", updated_at="2026-01-01"
    )
    internal = dict(
        current,
        answer="Microscopes are available.",
        audience="internal",
        updated_at="2026-02-01",
    )
    rows = [internal, original, current]
    family = faq.current(rows, coach=False)
    staff = faq.current(rows, coach=True)
    for index, item in [(family, "binoculars"), (staff, "microscopes")]:
        response = faq.search(index, f"Can I borrow {item}?")
        assert item in response["results"][0]["answer"].lower()
    for term in ("telescopes", "microscopes", "spectrometers"):
        with pytest.raises(Problem) as exc:
            faq.search(family, f"Can I borrow {term}?")
        assert exc.value.code == "not_found"


def test_new_detail_becomes_searchable_without_changing_the_matcher():
    import faq

    row = dict(
        read("faqs")[0],
        question="How do workshops work?",
        answer="Workshop recordings are available after class.",
    )
    result = faq.search(
        faq.current([row], coach=False), "Are workshop recordings available?"
    )
    assert result["results"][0]["answer"] == row["answer"]
