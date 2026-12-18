"""Search the latest FAQ records visible to the caller."""

import calendar
import logging
import math
import os
import re
from collections import Counter
from dataclasses import dataclass
from difflib import get_close_matches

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
    "how quickly": "duration",
    "how frequently": "frequency",
    "in full": "full",
    "up front": "full",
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
    "discount": "discounts cheaper savings reduced reduction",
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
    "count": "counts counted counting",
    "reply": "respond response",
    "log": "logs logged logging",
    "approval": "approve approves approved",
    "acknowledge": "acknowledgement acknowledgment acknowledged",
    "visible": "view see visibility",
    "full": "upfront",
    "time": "times",
    "percent": "percentage",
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
# These words refine a match but cannot establish a topic on their own.
MODIFIERS = frozenset(
    re.findall(
        r"\w+",
        """
current existing usual standard general guidance help advice explain know
contain contains put sent send receive given every any after before during must
limit minimum maximum required range amount time last start end close
""",
    )
)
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
    answer: frozenset[str]
    evidence: frozenset[str]


@dataclass(frozen=True)
class Index:
    policies: dict[str, Policy]
    weights: dict[str, float]
    vectors: object | None = None


def evidence_for(row, question, answer):
    """Infer time concepts from the units and schedules in the record."""
    evidence = set(question | answer)
    if answer & {"week", "day", "month", "hours", "duration", "year"}:
        evidence.add("duration")
    if "%" in row["answer"]:
        evidence.add("percent")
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
        answer = terms(row["answer"])
        index[key] = Policy(row, question, answer, evidence_for(row, question, answer))
    # Rare terms carry more information. Count only the caller's visible versions.
    counts = Counter(term for policy in index.values() for term in policy.evidence)
    weights = {
        term: 1 + math.log((1 + len(index)) / (1 + count))
        for term, count in counts.items()
    }
    mode = os.getenv("FAQ_MODE", "lexical")
    if mode == "lexical" or not index:
        return Index(index, weights)
    try:
        from semantic import VectorIndex

        return Index(index, weights, VectorIndex(mode, tuple(index.values())))
    except (ImportError, OSError, RuntimeError) as exc:
        if os.getenv("FAQ_REQUIRE_MODEL") == "1":
            raise
        logging.getLogger(__name__).warning(
            "MiniLM unavailable. Using lexical search. %s", exc
        )
        return Index(index, weights)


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
    return words


def correct_spelling(word, weights):
    """Correct only long words with one close match in the visible vocabulary."""
    if len(word) < 6 or word in weights or word in MODIFIERS:
        return word
    near = get_close_matches(word, weights, n=2, cutoff=0.88)
    return near[0] if len(near) == 1 else word


def rank(index, key):
    """Combine weighted word coverage with question overlap and spelling similarity."""
    query = intent(key)
    words = {correct_spelling(w, index.weights) for w in query}
    core = words - MODIFIERS - CONTEXT
    if not core or core == {"duration"}:
        core |= words & {"alcovia", "programme"}
    if not core or core <= BROAD or core in ({"duration"}, {"contact"}, {"change"}):
        return []
    # A proposed quantity can differ from the policy. Keep the unit as evidence.
    if core & {"hours", "week", "month", "day", "year", "percent"}:
        core = {w for w in core if not w.isdecimal()}
    matches = []
    for policy in index.policies.values():
        if not core <= policy.evidence:
            continue
        # A coach can arrange a mentor change. The two roles are not interchangeable.
        if "change" in words and not (words & {"coach", "mentor"}) <= policy.question:
            continue
        # Prefer explicit question matches. Give less weight to context and corrections.
        score = sum(
            index.weights[w]
            * (2 if w in policy.question else 1 if w in policy.answer else 0.5)
            * (1 if w in core else 0.25)
            * (1 if w in query else 0.85)
            for w in sorted(words & policy.evidence)
        )
        score /= 1 + 0.05 * len(policy.question)
        matches.append((score, policy))
    return sorted(matches, key=lambda pair: pair[0], reverse=True)


def lexical(index, key):
    """Return one supported policy or ask the caller to narrow the question."""
    winner = index.policies.get(key)
    if winner is None:
        ranked = rank(index, key)
        if not ranked:
            parts = re.split(r"\b(?:and|or)\b", key)
            if len(parts) > 1:
                choices = [rank(index, part) for part in parts]
                if all(choices):
                    raise Problem(
                        "needs_clarification", "Which program topic do you mean?"
                    )
                # For two alternatives about one subject, one policy may resolve the choice.
                if (
                    len(parts) == 2
                    and "or" in key.split()
                    and (intent(parts[0]) & intent(parts[1])) - CONTEXT - BROAD
                ):
                    ranked = choices[0] or choices[1]
        if not ranked:
            raise Problem("not_found", "No FAQ answers this question.")
        if len(ranked) > 1 and ranked[1][0] >= 0.98 * ranked[0][0]:
            raise Problem("needs_clarification", "Which program topic do you mean?")
        winner = ranked[0][1]
    return winner


def verified(index, query, key):
    """Verify semantic candidates when a lexical match is missing or indirect."""
    if key in index.policies:
        return index.policies[key]
    baseline = None
    try:
        baseline = lexical(index, key)
    except Problem as error:
        if error.code != "not_found":
            raise

    # A related topic is insufficient. Each remaining constraint must have
    # independent support in the visible question or answer.
    # A processing time does not establish how often an action is allowed.
    # Keep timing qualifiers even if the lexical ranker treats them as context.
    qualifiers = set(key.split()) & {
        "every",
        "each",
        "per",
        "before",
        "after",
        "during",
        "without",
        "only",
    }
    words = (intent(key) - MODIFIERS - {"alcovia", "programme"}) | qualifiers
    if baseline and (not words or words <= baseline.question):
        return baseline
    if not words or words <= BROAD or words in ({"duration"}, {"contact"}, {"change"}):
        if baseline:
            return baseline
        raise Problem("not_found", "No FAQ answers this question.")
    candidates = index.vectors.shortlist(query)
    if index.vectors.mode == "nli":
        candidates = [(p, s) for p, s in candidates if preserves_duration(p, key)]
    supported = [
        (policy, score)
        for policy, score in candidates
        if score >= 0.58 and covers(policy, words, qualifiers)
    ]
    # An overview may mention several unrelated facts in the same answer.
    # Prefer a specific policy only when its question covers more query terms.
    if baseline and (
        not supported
        or len(words & supported[0][0].question) <= len(words & baseline.question)
    ):
        return baseline
    if not supported and index.vectors.mode == "nli":
        return infer(index, candidates, key, words, qualifiers)
    if not supported:
        raise Problem("not_found", "No FAQ answers this question.")
    if len(supported) > 1 and supported[0][1] - supported[1][1] < 0.06:
        raise Problem("needs_clarification", "Which program topic do you mean?")
    return supported[0][0]


# Group equivalent expressions without mapping queries to specific FAQ records.
CHANGE = {"change", "new", "another", "replacement", "reassign"}
EQUIVALENTS = (
    CHANGE,
    {"reschedule", "rearrange", "rebooking", "rescheduling"},
    {"report", "update", "summary"},
    {"pause", "suspend", "suspension"},
    {"discount", "rebate", "concession"},
    {"support", "assistance"},
    {"hours", "opening", "open"},
    {"duration", "last", "length"},
    {"programme", "course"},
    {"individual", "personal"},
    {"student", "teenager", "teenagers"},
    {"age", "aged"},
    {"family", "families"},
    {"book", "reserve", "schedule"},
    {"cost", "price", "fee"},
    {"obtain", "receive", "get"},
    {"application", "apply", "applying"},
    {"contact", "messaging", "reach"},
    {"finish", "complete", "finishing"},
    {"mentor", "mentoring"},
)


def covers(policy, words, qualifiers):
    """Allow paraphrases but reject unexplained qualifiers, units and numbers."""
    text = policy.row["question"] + " " + policy.row["answer"]
    if not qualifiers <= set(normalize(text).split()):
        return False
    evidence = set(policy.evidence) | qualifiers
    for group in EQUIVALENTS:
        if group & policy.evidence:
            evidence.update(group)
    # These verbs describe the request, not a condition on the policy.
    required = words - {"arrange", "assigned", "shared", "request", "requesting"}
    if not required or not required <= evidence:
        return False
    # A change of one role does not imply a change of another role.
    if required & CHANGE:
        return (required & {"mentor", "coach"}) <= policy.question
    return True


def hypothesis(key):
    """Convert simple permission questions to claims. Other forms use a coverage proxy."""
    match = re.fullmatch(r"(can|could|may) (i|we) (.+)", key)
    if match:
        return "I can " + match[3] + "."
    return "The policy answers the question: " + key + "?"


def preserves_duration(policy, key):
    """A waiting period does not establish how long an arrangement can last."""
    pattern = r"\bfor (?:just |only )?(\w+ (?:days?|weeks?|months?|years?))\b"
    periods = re.findall(pattern, key)
    return all("for " + period in normalize(policy.row["answer"]) for period in periods)


def infer(index, candidates, key, words, qualifiers):
    """Use NLI only when lexical and term coverage checks found no answer."""
    claim = hypothesis(key)
    supported = []
    for policy, similarity in candidates:
        if similarity < 0.56 or not (words - qualifiers) & policy.evidence:
            continue
        text = policy.row["question"] + " " + policy.row["answer"]
        if not (qualifiers - {"after", "before", "during"}) <= set(
            normalize(text).split()
        ):
            continue
        confidence = index.vectors.verifier.score(policy, claim)
        if confidence >= 0.88:
            supported.append((0.5 * (confidence + similarity), policy))
    supported.sort(key=lambda item: item[0], reverse=True)
    if not supported:
        raise Problem("not_found", "No FAQ answers this question.")
    if len(supported) > 1 and supported[0][0] - supported[1][0] < 0.05:
        raise Problem("needs_clarification", "Which program topic do you mean?")
    return supported[0][1]


def search(index, query):
    """Use only the policies that passed the audience and revision checks."""
    key = normalize(query)
    if index.vectors is None:
        winner = lexical(index, key)
    elif index.vectors.mode in ("verified", "nli"):
        winner = verified(index, query, key)
    elif index.vectors.mode == "semantic":
        winner = index.vectors.select(query)
    else:
        try:
            winner = lexical(index, key)
        except Problem as error:
            if error.code != "not_found":
                raise
            words = intent(key) - CONTEXT - MODIFIERS
            if words <= BROAD or words in ({"duration"}, {"contact"}, {"change"}):
                raise
            winner = index.vectors.select(query, words)
    return {
        "results": [
            {k: winner.row[k] for k in ("faq_id", "question", "answer", "updated_at")}
        ]
    }
