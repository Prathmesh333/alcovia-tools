"""Find the current policy that answers the caller's question."""

import re
from functools import lru_cache

from contract import Problem

# Keep common words out of the score. A session alone does not identify a policy.
PHRASES = {
    "pay less": "discount",
    "due date": "deadline",
    "closing date": "deadline",
    "last date": "deadline",
    "money back": "refund",
    "change the time": "reschedule",
    "change session time": "reschedule",
    "no show": "miss",
    "how long": "duration",
    "how often": "frequency",
    "time off": "pause",
    "second child": "sibling",
    "sign up": "onboarding",
    "get the app": "download",
    "working hours": "hours",
    "office hours": "hours",
    "service level agreement": "sla",
    "what is alcovia": "overview programme",
    "what does alcovia do": "overview programme",
    "what is the program": "overview programme",
    "what is the programme": "overview programme",
    "change my session": "reschedule",
    "change a session": "reschedule",
    "no sessions": "winter break",
    "session timings": "session duration",
    "check in": "check",
    "who can see": "privacy",
    "switch mentor": "change mentor",
    "personal information": "data",
}
GROUPS = {
    "reschedule": "move moving moved postpone shift rescheduling rescheduled reschedules rebook notice",
    "miss": "missed misses missing skip skipped absent absence",
    "refund": "refunds refundable reimbursement",
    "duration": "length minutes long",
    "report": "reports reporting",
    "change": "switch replace different changing",
    "contact": "reach message talk connect",
    "programme": "program",
    "workshop": "workshops",
    "pause": "paused pausing freeze hold",
    "payment": "pay payments instalments installments",
    "card": "cards",
    "discount": "discounts cheaper savings",
    "deadline": "deadlines due",
    "exam": "exams examinations examination",
    "travel": "travelling traveling",
    "sibling": "siblings",
    "break": "breaks holidays holiday vacation vacations",
    "data": "privacy protected protection secure security",
    "retention": "renewal renew",
    "escalation": "escalations escalate sla",
    "hours": "timings",
    "certificate": "certificates certification",
    "university": "universities college applications admissions application",
    "roadmap": "roadmaps milestones",
    "download": "install",
    "tracked": "track tracking",
}
ALIASES = {word: key for key, words in GROUPS.items() for word in words.split()}
# These details need evidence in the visible question or answer.
SEASONS = {"winter", "spring", "summer", "autumn", "fall"}
DETAILS = SEASONS | {"deadline", "exam", "travel", "card", "gift", "upi"}
TOPICS = (set(GROUPS) - DETAILS) | {
    "support",
    "whatsapp",
    "progress",
    "frequency",
}


def normalize(text):
    """Build a lookup key that ignores case, punctuation and extra spaces."""
    return " ".join(re.findall(r"[a-z0-9]+", text.casefold()))


def terms(text):
    """Map phrases before individual words so 'money back' stays one concept."""
    for phrase, replacement in PHRASES.items():
        text = re.sub(r"\b" + phrase + r"\b", replacement, text)
    words = {ALIASES.get(word, word) for word in text.split()}
    # Keep the method as evidence even when it also identifies the payment topic.
    if words & {"card", "upi"}:
        words.add("payment")
    return words


@lru_cache(maxsize=128)
def policy_terms(text):
    """Cache terms from the FAQ records. Caller queries bypass this cache."""
    return terms(normalize(text))


def current(rows, coach):
    """Keep the newest visible answer for each question."""
    latest = {}
    for row in rows:
        # An internal revision must never replace the answer that a family can read.
        if row["audience"] != "all" and not (coach and row["audience"] == "internal"):
            continue
        key = normalize(row["question"])
        if key not in latest or row["updated_at"] > latest[key]["updated_at"]:
            latest[key] = row
    return latest


def supported(words):
    """Exclude known gaps such as refund processing times and workshop locations."""
    if words & {"tuition", "fee", "fees"} and not words & {
        "sibling",
        "payment",
        "refund",
    }:
        return False
    if words & {
        "cost",
        "costs",
        "price",
        "pricing",
        "salary",
        "scholarships",
        "scholarship",
    }:
        return False
    if "payment" in words and words & {
        "details",
        "update",
        "failed",
        "failure",
        "history",
    }:
        return False
    if "workshop" in words and words & {"venue", "where", "location", "miss"}:
        return False
    if "whatsapp" in words and words & {"number", "phone"}:
        return False
    processing = {"take", "takes", "processing", "arrive", "processed"}
    return not ("refund" in words and words & processing)


def query_terms(key):
    """Use the surrounding words to distinguish a booking change from other requests."""
    words = terms(key)
    if not supported(words):
        raise Problem("not_found", "No FAQ answers this question.")
    # 'Move to London' and 'move my session' share a verb but have different meanings.
    raw = set(key.split())
    booking = raw & {
        "session",
        "sessions",
        "appointment",
        "booking",
        "class",
        "appointments",
    }
    if booking and "change" in words and words & {"time", "date", "day", "slot"}:
        words = (words - {"change"}) | {"reschedule"}
    if not booking and not any(w.startswith("reschedul") for w in raw):
        words -= {"reschedule", "miss"}
    # A student can request a personal pause during the program.
    # A seasonal break refers to the program calendar.
    if (
        "break" in words
        and not words & SEASONS
        and words & {"exam", "travel", "take", "taking"}
    ):
        words = (words - {"break"}) | {"pause"}
    if "data" in words and not raw & {
        "privacy",
        "protect",
        "protected",
        "protection",
        "secure",
        "security",
        "safe",
        "access",
        "visible",
        "see",
        "information",
    }:
        words.discard("data")
    if "download" in words and "app" not in words:
        raise Problem("not_found", "No FAQ answers this question.")
    return words


def relevance(words, question, row):
    """Return zero when the question lacks enough context for this policy."""
    q = policy_terms(question)
    shared = words & q & TOPICS
    if not shared or shared <= {"discount", "frequency"}:
        return 0
    answer = policy_terms(row["answer"])
    if not (words & DETAILS) <= (q | answer):
        return 0
    if "change" in shared and "mentor" not in words:
        return 0
    if "contact" in shared and "coach" not in words:
        return 0
    if shared <= {"hours", "support"} and not words & {"whatsapp", "support"}:
        return 0
    if shared == {"support"} and len(words) > 1:
        return 0
    if "duration" in shared and not words & {
        "session",
        "sessions",
        "mentor",
        "check",
    }:
        return 0
    if (
        "progress" in shared
        and "frequency" in q
        and not words & {"report", "frequency", "parents", "parent"}
    ):
        return 0
    if shared == {"programme"} and ("overview" not in words or "alcovia" not in q):
        return 0
    # Give topic matches more weight than supporting words in the question or answer.
    return (
        5 * len(shared)
        + len(words & q & {"mentor", "coach", "session", "parent", "app"})
        + len(words & answer & TOPICS)
    )


def search(index, query):
    """Prefer an exact question. Rank alternatives only when the wording differs."""
    key = normalize(query)
    winner = index.get(key)
    if winner is None:
        words = query_terms(key)
        ranked = []
        for question, row in index.items():
            score = relevance(words, question, row)
            if score:
                ranked.append((score, row))
        if not ranked:
            raise Problem("not_found", "No FAQ answers this question.")
        ranked.sort(key=lambda pair: pair[0], reverse=True)
        # Ask the caller to separate competing topics instead of guessing their intent.
        if len(ranked) > 1 and (ranked[0][0] == ranked[1][0] or words & {"and", "or"}):
            raise Problem("needs_clarification", "Which program topic do you mean?")
        winner = ranked[0][1]
    return {
        "results": [
            {k: winner[k] for k in ("faq_id", "question", "answer", "updated_at")}
        ]
    }
