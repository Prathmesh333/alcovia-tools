"""Search the latest FAQ records visible to the caller."""

import calendar
import re
from dataclasses import dataclass

from contract import Problem

# Apply the same vocabulary to questions, answers and queries.
PHRASES = {
    "money back": "refund",
    "pay less": "discount",
    "due date": "deadline",
    "closing date": "deadline",
    "last date": "deadline",
    "no show": "miss",
    "how long": "duration",
    "how often": "frequency",
    "time off": "pause",
    "second child": "sibling",
    "working hours": "hours",
    "office hours": "hours",
    "service level agreement": "sla",
    "one on one": "individual",
    "1 on 1": "individual",
    "check ins": "checkin",
    "check in": "checkin",
    "no sessions": "break",
    "personal information": "data",
    "pro rata": "partial",
    "credit card": "card",
    "debit card": "card",
    "credit cards": "card",
    "debit cards": "card",
    "mobile app": "app",
    "access to": "access",
    "how fast": "duration",
}
GROUPS = {
    "reschedule": "move moving moved postpone shift rescheduling rescheduled reschedules rebook",
    "session": "sessions appointment appointments booking bookings",
    "miss": "missed misses missing skip skipped absent absence",
    "refund": "refunds refundable reimbursement",
    "duration": "length minutes long",
    "report": "reports reporting",
    "change": "switch replace different changing",
    "contact": "reach message talk connect",
    "programme": "program",
    "workshop": "workshops",
    "pause": "paused pausing freeze hold",
    "payment": "pay payments",
    "instalment": "instalments installments installment",
    "card": "cards",
    "discount": "discounts cheaper savings",
    "deadline": "deadlines due",
    "exam": "exams examinations examination",
    "travel": "travelling traveling",
    "sibling": "siblings",
    "break": "breaks holidays holiday vacation vacations",
    "data": "privacy protected protection secure security protect",
    "retention": "renewal renew",
    "escalation": "escalations escalate",
    "hours": "timings",
    "certificate": "certificates certification",
    "university": "universities college",
    "application": "applications admissions",
    "roadmap": "roadmaps",
    "milestone": "milestones",
    "download": "install",
    "track": "tracked tracking",
    "age": "ages aged",
    "complete": "completion completed completing",
    "coach": "coaches",
    "mentor": "mentors",
    "parent": "parents",
    "student": "students child children teen teens",
    "week": "weeks",
    "day": "days",
    "month": "months",
    "count": "counts",
    "reply": "respond response",
}
ALIASES = {word: key for key, words in GROUPS.items() for word in words.split()}
PHRASE = re.compile(r"\b(?:" + "|".join(map(re.escape, PHRASES)) + r")\b")

# Keep unknown nouns and modifiers. They may describe a detail the policy lacks.
FILLER = frozenset(
    re.findall(
        r"\w+",
        """
a an the i we you my our your their me to for at in into on by with about from as
of and or do does did can could will would should may is am are be been has have
how what when where which who why if there it this that s get give receive use
please tell explain need want like include includes offer join available accepted
again much many per policy rules information details run take takes period while
""",
    )
)
WEEKDAYS = {day.lower() for day in calendar.day_name}
ALIASES.update({day + "s": day for day in WEEKDAYS})
CONTEXT = {"alcovia", "programme", "student", "parent"}
BROAD = {
    "mentor",
    "coach",
    "session",
    "fee",
    "day",
    "month",
    "week",
    "hours",
    "frequency",
    "discount",
    "access",
}


def normalize(text):
    """Ignore punctuation and case when comparing questions."""
    return " ".join(re.findall(r"[a-z0-9]+", text.casefold()))


def terms(text):
    """Preserve phrases before mapping individual words to their common form."""
    text = PHRASE.sub(lambda match: PHRASES[match[0]], normalize(text))
    return frozenset(ALIASES.get(w, w) for w in text.split() if w not in FILLER)


@dataclass(frozen=True)
class Policy:
    row: dict
    question: frozenset[str]
    evidence: frozenset[str]


def evidence_for(row, question):
    """Infer time concepts from the units and schedules in the record."""
    answer = terms(row["answer"])
    evidence = set(question | answer)
    if answer & {"week", "day", "month", "hours", "duration"}:
        evidence.add("duration")
    if answer & WEEKDAYS:
        evidence.add("day")
    if re.search(r"\b\d+\s*(am|pm)\b", row["answer"], re.IGNORECASE):
        evidence.update({"hours", "open", "closed"})
    # A range such as Monday to Friday supports a query about any weekday.
    if any(
        left in WEEKDAYS and right in WEEKDAYS
        for left, right in re.findall(r"\b(\w+) to (\w+)\b", normalize(row["answer"]))
    ):
        evidence.update(WEEKDAYS)
    return frozenset(evidence)


def current(rows, coach):
    """Filter by audience before indexing the newest version of each question."""
    latest = {}
    for row in rows:
        if row["audience"] != "all" and not (coach and row["audience"] == "internal"):
            continue
        key = normalize(row["question"])
        if key not in latest or row["updated_at"] > latest[key]["updated_at"]:
            latest[key] = row

    index = {}
    for key, row in latest.items():
        question = terms(key)
        index[key] = Policy(row, question, evidence_for(row, question))
    return index


def intent(key):
    """Separate the requested detail from the general program context."""
    raw = set(key.split())
    words = set(terms(key))
    if "session" in words and "change" in words and "mentor" not in words:
        words -= {"change", "time", "date", "day", "slot"}
        words.add("reschedule")
    if "break" in words and words & {"exam", "travel"}:
        words.remove("break")
        words.add("pause")
    if "payment" in words:
        words -= {"fee", "fees"}
    if "data" in words and "access" in words:
        words.remove("access")
    if "support" in words:
        words.discard("contact")
    if "refund" in words and raw & {"take", "takes"}:
        words.add("processing")
    return words - CONTEXT or words & {"alcovia", "programme"}


def rank(index, words):
    """Require evidence for every detail. Prefer matches in the policy question."""
    if not words or words <= BROAD or words in ({"duration"}, {"contact"}, {"change"}):
        return []
    matches = []
    for policy in index.values():
        if not words <= policy.evidence:
            continue
        # A coach can arrange a mentor change. The two roles are not interchangeable.
        if "change" in words and not (words & {"coach", "mentor"}) <= policy.question:
            continue
        # For answer-only matches, prefer a focused question over a broader one.
        score = (len(words & policy.question), -len(policy.question))
        matches.append((score, policy))
    return sorted(matches, key=lambda pair: pair[0], reverse=True)


def search(index, query):
    """Return one supported policy or ask the caller to narrow the question."""
    key = normalize(query)
    winner = index.get(key)
    if winner is None:
        ranked = rank(index, intent(key))
        if not ranked:
            parts = re.split(r"\b(?:and|or)\b", key)
            if len(parts) > 1 and all(rank(index, intent(part)) for part in parts):
                raise Problem("needs_clarification", "Which program topic do you mean?")
            raise Problem("not_found", "No FAQ answers this question.")
        if len(ranked) > 1 and ranked[0][0] == ranked[1][0]:
            raise Problem("needs_clarification", "Which program topic do you mean?")
        winner = ranked[0][1]
    return {
        "results": [
            {k: winner.row[k] for k in ("faq_id", "question", "answer", "updated_at")}
        ]
    }
