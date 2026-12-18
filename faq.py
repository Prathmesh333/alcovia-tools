import re
from functools import lru_cache

from contract import Problem

# Keep common words out of the score. A session alone does not identify a policy.
PHRASES = {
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
    "pause": "paused freeze breaktime hold",
    "payment": "pay payments instalments installments upi cards",
    "sibling": "siblings",
    "break": "holidays holiday vacation",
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
TOPICS = set(GROUPS) | {
    "winter",
    "support",
    "whatsapp",
    "progress",
    "frequency",
    "discount",
}


def normalize(text):
    return " ".join(re.findall(r"[a-z0-9]+", text.casefold()))


def terms(text):
    for phrase, replacement in PHRASES.items():
        text = re.sub(r"\b" + phrase + r"\b", replacement, text)
    return {ALIASES.get(word, word) for word in text.split()}


@lru_cache(maxsize=128)
def policy_terms(text):
    return terms(normalize(text))


def current(rows, coach):
    latest = {}
    for row in rows:
        if row["audience"] != "all" and not (coach and row["audience"] == "internal"):
            continue
        key = normalize(row["question"])
        if key not in latest or row["updated_at"] > latest[key]["updated_at"]:
            latest[key] = row
    return latest


def supported(words):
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
    processing = {"take", "takes", "processing", "arrive", "processed"}
    return not ("refund" in words and words & processing)


def search(index, query):
    key = normalize(query)
    words = terms(key)
    if not supported(words):
        raise Problem("not_found", "No FAQ answers this question.")
    if key in index:
        winner = index[key]
    else:
        ranked = []
        for question, row in index.items():
            q = policy_terms(question)
            shared = words & q & TOPICS
            if not shared or shared <= {"discount", "frequency"}:
                continue
            if "change" in shared and "mentor" not in words:
                continue
            if "contact" in shared and "coach" not in words:
                continue
            if shared <= {"hours", "support"} and not words & {"whatsapp", "support"}:
                continue
            if shared == {"support"} and len(words) > 1:
                continue
            if "duration" in shared and not words & {
                "session",
                "sessions",
                "mentor",
                "check",
            }:
                continue
            if (
                "progress" in shared
                and "frequency" in q
                and not words & {"report", "frequency", "parents", "parent"}
            ):
                continue
            if shared == {"programme"} and (
                "overview" not in words or "alcovia" not in q
            ):
                continue
            score = (
                5 * len(shared)
                + len(words & q & {"mentor", "coach", "session", "parent", "app"})
                + len(words & policy_terms(row["answer"]) & TOPICS)
            )
            ranked.append((score, row))
        if not ranked:
            raise Problem("not_found", "No FAQ answers this question.")
        ranked.sort(key=lambda pair: pair[0], reverse=True)
        if len(ranked) > 1 and ranked[0][0] == ranked[1][0]:
            raise Problem("needs_clarification", "Which program topic do you mean?")
        winner = ranked[0][1]
    return {
        "results": [
            {k: winner[k] for k in ("faq_id", "question", "answer", "updated_at")}
        ]
    }
