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
