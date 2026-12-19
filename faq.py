"""Search the latest FAQ records visible to the caller."""

import calendar
import math
import os
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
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
    "age group": "age",
    "as well as": "and",
    "how much time": "duration",
    "set aside": "allow",
    "year long": "year",
    "second kid": "sibling",
    "noon": "12 pm",
    "midnight": "12 am",
    "one to one": "individual",
    "on my behalf": "for",
    "able to": "can",
    "scheduled session": "session",
    "student records": "student data",
    "keep track": "track",
    "keeps track": "track",
    "written updates": "written report",
    "operating hours": "hours",
    "hours of operation": "hours",
    "age range": "age",
    "years old": "age",
    "year old": "age",
    "year olds": "age",
    "somebody else": "different",
    "time limit": "deadline",
}
GROUPS = {
    "reschedule": "move moving moved postpone shift shifting rescheduling rescheduled reschedules rebook rearrange",
    "session": "sessions appointment appointments booking bookings",
    "miss": "missed misses missing skip skips skipped skipping absent absence",
    "refund": "refunds refundable reimbursement",
    "duration": "length minutes long",
    "report": "reports reporting",
    "change": "switch replace replacement different changing switching",
    "contact": "reach message messages talk connect messaging contacts",
    "programme": "program",
    "workshop": "workshops",
    "pause": "paused pausing freeze hold suspend suspension",
    "payment": "pay payments paying",
    "method": "methods options option",
    "instalment": "instalments installments installment",
    "card": "cards",
    "discount": "discounts cheaper savings reduced reduction concession",
    "deadline": "deadlines due",
    "exam": "exams examinations examination",
    "travel": "travelling traveling",
    "sibling": "siblings",
    "break": "breaks holidays holiday vacation vacations",
    "data": "privacy protected protection secure security protect",
    "retention": "renewal renew",
    "escalation": "escalations escalate",
    "certificate": "certificates certification",
    "university": "universities college",
    "application": "applications admissions apply applying",
    "roadmap": "roadmaps",
    "milestone": "milestones",
    "download": "install",
    "track": "tracked tracking",
    "age": "ages aged",
    "complete": "completion completed completing finish finished",
    "coach": "coaches",
    "mentor": "mentors mentoring",
    "parent": "parents",
    "student": "students child children kid kids teen teens teenager teenagers",
    "week": "weeks weekly",
    "day": "days",
    "month": "months monthly",
    "year": "years yearly yearlong",
    "quarter": "quarterly quarters",
    "support": "assistance",
    "open": "opens opening",
    "hours": "hour timings",
    "date": "dates",
    "higher": "larger greater",
    "help": "assist",
    "resolve": "resolved resolution resolving",
    "start": "starts started starting begin begins began beginning",
    "update": "updated updates updating",
    "count": "counts counted counting",
    "reply": "respond response replies",
    "log": "logs logged logging record recorded",
    "approval": "approve approves approved",
    "acknowledge": "acknowledgement acknowledgment acknowledged",
    "visible": "view see visibility",
    "full": "upfront entire",
    "time": "times",
    "percent": "percentage",
}
ALIASES = {word: key for key, words in GROUPS.items() for word in words.split()}
NUMBERS = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty"
ALIASES.update({word: str(n) for n, word in enumerate(NUMBERS.split())})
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
us might possible allowed allow accept expect still also included
""",
    )
)
WEEKDAYS = {day.lower() for day in calendar.day_name}
MONTHS = {month.lower() for month in calendar.month_name if month}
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
request requesting needed each besides designed aimed involve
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
    intervals: frozenset[tuple[str, str]]


@dataclass(frozen=True)
class Index:
    policies: dict[str, Policy]
    weights: dict[str, float]
    vectors: object | None = None
    reranker: object | None = None


TIME_UNITS = {"hours", "week", "month", "day", "year", "duration"}
PERIOD = re.compile(
    r"\b(every|each|per|for) (?:just |only |the next |up to )?(?:\w+ )?"
    r"(days?|weeks?|months?|years?|hours?|minutes?)\b"
)


def periods(text):
    """Preserve the difference between a waiting time and a requested duration."""
    return {
        ("duration" if prep == "for" else "frequency", ALIASES.get(unit, unit))
        for prep, unit in PERIOD.findall(text)
    }


def evidence_for(row, question, answer):
    """Infer time concepts from the units and schedules in the record."""
    evidence = set(question | answer)
    if answer & TIME_UNITS:
        evidence.add("duration")
    if "%" in row["answer"]:
        evidence.add("percent")
    if "individual" in answer:
        evidence.add("personal")
    if answer & {"month", "quarter"}:
        evidence.add("frequency")
    if "within" in answer and "duration" in evidence:
        evidence.add("deadline")
    if "age" in answer:
        for low, high in re.findall(r"\b(\d{1,2})[-–](\d{1,2})\b", row["answer"]):
            evidence.update(str(n) for n in range(int(low), int(high) + 1))
    if answer & MONTHS:
        evidence.add("date")
    if answer & WEEKDAYS:
        evidence.add("day")
    if re.search(r"\b\d+\s*(am|pm)\b", row["answer"], re.IGNORECASE):
        evidence.update({"hours", "open", "closed", "schedule"})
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
        source = key + " " + normalize(row["answer"])
        intervals = periods(source)
        # A policy can express a frequency as "three times a month".
        intervals.update(
            ("frequency", u) for u in re.findall(r"\ba (day|week|month|year)\b", source)
        )
        index[key] = Policy(
            row,
            question,
            answer,
            evidence_for(row, question, answer),
            frozenset(intervals),
        )
    # Rare terms carry more information. Count only the caller's visible versions.
    counts = Counter(term for policy in index.values() for term in policy.evidence)
    weights = {
        term: 1 + math.log((1 + len(index)) / (1 + count))
        for term, count in counts.items()
    }
    vectors = None
    mode = os.getenv("FAQ_MODE", "lexical")
    reranker = None
    if index and mode in ("parallel", "rerank"):
        from semantic import VectorIndex

        vectors = VectorIndex(tuple(index.values()))
        if mode == "rerank":
            from semantic import cross_encoder

            reranker = cross_encoder()
    return Index(index, weights, vectors, reranker)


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
    if "change" in words or "reschedule" in words:
        words.discard("arrange")
    if words & {"mentor", "coach"} and words & {"new", "another"}:
        words -= {"new", "another", "assigned"}
        words.add("change")
    if "pause" in words:
        words.discard("temporarily")
    if "break" in words and "session" in words:
        words -= {"session", "held", "over"}
    if "report" in words:
        words.discard("shared")
    if "and" in raw:
        words.discard("both")
    if "payment" in words and "full" in words:
        words.discard("instead")
    if "payment" in words or "download" in words:
        words -= {"through", "over"}
    if "percent" in words:
        words.discard("over")
    if "refund" in words:
        words -= {"claim", "window", "soon"}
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
    if core & (TIME_UNITS | {"percent", "am", "pm"}):
        core = {w for w in core if not w.isdecimal()}
    requested = periods(key)
    matches = []
    for policy in index.policies.values():
        if not core <= policy.evidence:
            continue
        if not requested <= policy.intervals:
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
        # Prefer a question about the subject itself over a longer question
        # that adds an unrelated action or condition.
        score /= 1 + 0.12 * len(policy.question - words)
        if "duration" in query and re.search(
            r"\b\w+[- ]long\b", policy.row["answer"], re.IGNORECASE
        ):
            score *= 1.2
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


# Bound concurrent CPU inference across requests. Lexical ranking runs on the caller.
POOL = ThreadPoolExecutor(max_workers=2)
# Discourse words can lower lexical coverage without adding a policy constraint.
GRAMMAR = frozenset(
    [
        "they",
        "them",
        "very",
        "both",
        "find",
        "look",
        "let",
        "say",
        "said",
        "exactly",
        "really",
        "even",
        "actually",
        "provide",
        "provides",
        "trying",
    ]
)


def recover(key, ranked):
    """Fuse semantic similarity and term coverage without dropping constraints."""
    words = intent(key) - MODIFIERS - CONTEXT - GRAMMAR
    if not ranked or words <= BROAD or words in ({"duration"}, {"contact"}, {"change"}):
        return None
    candidates = []
    for similarity, policy in ranked:
        coverage = len(words & policy.evidence) / len(words)
        candidates.append((0.8 * similarity + 0.2 * coverage, policy))
    candidates.sort(key=lambda pair: pair[0], reverse=True)
    score, policy = candidates[0]
    if score < 0.62 or (len(candidates) > 1 and score - candidates[1][0] < 0.07):
        return None
    if not periods(key) <= policy.intervals or not words <= policy.evidence:
        return None
    return policy


# These words express a comparison or describe how to read a rule.
# They do not introduce another actor, communication channel or service.
COMPARISON = frozenset(
    [
        "above",
        "below",
        "over",
        "under",
        "before",
        "after",
        "past",
        "within",
        "beyond",
        "earlier",
        "later",
        "less",
        "more",
        "longer",
        "shorter",
        "than",
        "same",
        "enough",
        "only",
        "first",
        "second",
        "third",
        "fourth",
        "last",
        "half",
        "twice",
        "once",
        "single",
        "whole",
        "full",
        "nearly",
        "exactly",
        "just",
        "too",
        "versus",
        "between",
        "equal",
        "least",
        "most",
        "greater",
        "lower",
        "higher",
        "big",
        "small",
        "large",
        "size",
        "maximum",
        "minimum",
    ]
)
PRESENTATION = frozenset(
    [
        "part",
        "parts",
        "point",
        "target",
        "measured",
        "cover",
        "covers",
        "show",
        "shows",
        "listed",
        "stated",
        "describe",
        "describes",
        "eligible",
        "qualify",
        "qualifies",
        "serve",
        "serves",
        "lets",
        "means",
        "way",
        "given",
        "giving",
        "take",
        "taking",
        "required",
        "require",
        "applies",
        "apply",
        "handling",
        "handles",
        "obtain",
        "arrange",
        "arranging",
        "arrive",
        "arrives",
        "family",
        "families",
        "another",
        "person",
        "annual",
    ]
)


def relevance(key, ranked):
    """Require both a relevant passage and evidence for the requested detail."""
    if not ranked:
        return None
    score, similarity, policy = ranked[0]
    if score < 0 or similarity < 0.32 or (len(ranked) > 1 and score - ranked[1][0] < 2):
        return None
    words = intent(key) - CONTEXT - MODIFIERS - GRAMMAR
    if words <= BROAD or not periods(key) <= policy.intervals:
        return None
    # A proposed value can contradict a policy. Keep the dimension of the value.
    missing = words - policy.evidence - COMPARISON - PRESENTATION
    if any(t.isdigit() for t in policy.evidence) or "%" in policy.row["answer"]:
        missing = {t for t in missing if not t.isdigit()}
    if policy.evidence & TIME_UNITS:
        missing -= TIME_UNITS
    if missing or not words & policy.evidence:
        return None
    return policy


def search(index, query):
    """Keep direct matches and clarifications. Rerank only unresolved queries."""
    key = normalize(query)
    future = None
    if (
        index.vectors
        and not index.reranker
        and key not in index.policies
        and len(query) <= 240
    ):
        future = POOL.submit(index.vectors.rank, query)
    try:
        winner = lexical(index, key)
    except Problem as error:
        if error.code != "not_found":
            raise
        if index.reranker and len(query) <= 240:
            shortlist = index.vectors.rank(query)[:5]
            winner = relevance(key, index.reranker.rank(query, shortlist))
        elif future is not None:
            winner = recover(key, future.result())
        else:
            raise
        if winner is None:
            raise
    else:
        if future is not None:
            future.result()
    return {
        "results": [
            {k: winner.row[k] for k in ("faq_id", "question", "answer", "updated_at")}
        ]
    }
