import pytest
from conftest import read

from benchmarks.compare import grade, references


def test_every_question_by_audience(call):
    visible = {staff: references(staff) for staff in (True, False)}
    for row in read("faqs"):
        for caller in ("P001", "ST001", "C01"):
            result = call("search_faqs", caller, query=row["question"])
            if row["audience"] == "internal" and caller != "C01":
                assert result["error"]["code"] == "not_found"
                continue
            expected = {"F002": "F017", "F003": "F018"}.get(
                row["faq_id"], row["faq_id"]
            )
            assert grade(expected, "-", result, visible[caller == "C01"]) == "correct"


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
    assert call("search_faqs", "P001", query=query)["error"]["code"] in {
        "not_found",
        "needs_clarification",
    }


def test_ambiguous_topics_need_clarification(call):
    result = call("search_faqs", "ST001", query="refund or reschedule")
    assert result["error"]["code"] == "needs_clarification"


@pytest.mark.parametrize(
    "caller,query,expected",
    [
        ("P004", "Do I pay less for my second child?", "F015"),
        ("ST003", "Can I take a break for exams?", "F011"),
        ("P002", "Can I use a card?", "F014"),
        ("ST003", "Is there a summer break?", None),
        ("P001", "What is the deadline for university applications?", None),
        ("P001", "Is it cheaper for siblings?", "F015"),
        ("ST002", "Can I take time off for travel?", "F011"),
        ("P002", "Are cards accepted?", "F014"),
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
        assert grade(expected, "-", result, references(False)) == "correct"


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
        ("What is the age range for the programme?", "F001"),
        ("How long does the programme last?", "F001"),
        ("How many minutes does a one-on-one mentor session last?", "F004"),
        ("Will a missed session be counted as used?", "F005"),
        ("How can I message the guidance coach?", "F006"),
        ("How frequently are progress reports sent to parents?", "F007"),
        ("Can my coach help if I need the download link again?", "F008"),
        ("Are workshops held every Saturday?", "F009"),
        ("Can I replace my current mentor?", "F010"),
        ("Is there a limit on how many weeks I can pause?", "F011"),
        ("Can the program be put on hold for travel?", "F011"),
        ("What does a student roadmap contain?", "F012"),
        ("Who logs progress after a check-in?", "F013"),
        ("Can I pay the full amount upfront?", "F014"),
        ("What percentage discount does a sibling get?", "F015"),
        ("Do siblings get a reduced fee?", "F015"),
        ("When does the winter break end?", "F016"),
        ("How many times a month may I move a session?", "F017"),
        ("Is 24 hours notice required to reschedule?", "F017"),
        ("Minimum notice to reschedule a session", "F017"),
        ("Is it a full refund or a partial refund?", "F018"),
        ("Can mentors see student data?", "F019"),
        ("What time does WhatsApp support close?", "F022"),
        ("Do students receive a certificate after completing the year?", "F023"),
        ("Who can approve a higher retention discount?", "F020"),
        ("How many working hours to acknowledge an escalation?", "F021"),
        ("How quickly must escalations be resolved?", "F021"),
    ],
)
def test_natural_policy_questions(call, query, expected):
    caller = "C03" if expected in {"F020", "F021"} else "P010"
    result = call("search_faqs", caller, query=query)
    assert result["ok"], result
    assert result["data"]["results"][0]["faq_id"] == expected


def test_ranking_uses_visible_records_and_survives_reordering():
    import faq

    def record(key, question, answer, audience="all"):
        return {
            "faq_id": key,
            "question": question,
            "answer": answer,
            "updated_at": "2026-02-08",
            "audience": audience,
        }

    lending = record("A", "Can I borrow microscopes?", "The library has microscopes.")
    storage = record(
        "B", "Where is the library?", "You can borrow microscopes at the library."
    )
    private = record("C", "How do I borrow a microscpe?", "Staff only.", "internal")
    for rows in ([lending, storage, private], [private, storage, lending]):
        index = faq.current(rows, coach=False)
        hit = faq.search(index, "How do I borrow a microscpe?")
        assert hit["results"][0]["answer"] == lending["answer"]


@pytest.mark.parametrize(
    "query",
    [
        "Can the workshop be streamed in French?",
        "Can I receive my certificate by courier?",
        "Can I reschedule a mentor session by SMS?",
        "What is the cancellation penalty for missing a session?",
    ],
)
def test_unverified_details_block_related_answers(call, query):
    assert call("search_faqs", "P010", query=query)["error"]["code"] in {
        "not_found",
        "needs_clarification",
    }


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
        ("Are quarterly payments accepted?", "F014"),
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
