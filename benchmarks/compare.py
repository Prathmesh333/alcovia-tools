"""Score first results separately from refusals. Use a temporary action log."""

import csv
import json
from collections import Counter, defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from benchmarks.service_checks import check_tools, request
from main import create_app
from service import DATA, Service


def grade(expected, related, result, visible):
    """Check every returned record for leaks and stale data before ranking the first."""
    if not result["ok"]:
        code = result["error"]["code"]
        if code not in {"not_found", "needs_clarification"}:
            return "incorrect"
        return "missed" if expected.startswith("F") else "declined"
    hits = result["data"]["results"]
    if not hits:
        return "incorrect"
    for hit in hits:
        source = visible.get(hit["faq_id"])
        if source is None or any(
            hit.get(k) != source[k] for k in ("question", "answer", "updated_at")
        ):
            return "unsafe"
    first = hits[0]["faq_id"]
    if first == expected:
        return "correct"
    return "partial" if first in related.split() else "incorrect"


def references(coach):
    """Build the expected audience and revision list independently of the matcher."""
    rows = json.loads((DATA / "faqs.json").read_text(encoding="utf8"))
    latest = {
        r["question"]: r
        for r in sorted(rows, key=lambda row: row["updated_at"])
        if r["audience"] == "all" or coach
    }
    return {r["faq_id"]: r for r in latest.values()}


def evaluate(client, files):
    visible = {coach: references(coach) for coach in (False, True)}
    cases = []
    for path in files:
        with path.open(encoding="utf8") as stream:
            for i, (group, expected, related, query) in enumerate(
                csv.reader(stream, delimiter="\t")
            ):
                staff = expected in visible[True] and expected not in visible[False]
                caller = "C02" if staff else ("P013" if i % 2 else "ST005")
                assert expected in visible[staff] or expected in {
                    "-",
                    "restricted",
                    "mixed",
                }
                assert related == "-" or set(related.split()) <= visible[staff].keys()
                result = request(client, caller, "search_faqs", query=query)
                label = grade(expected, related, result, visible[staff])
                hits = result.get("data", {}).get("results", [])
                actual = (
                    hits[0]["faq_id"] if hits else result.get("error", {}).get("code")
                )
                cases.append(
                    {
                        "group": group,
                        "query": query,
                        "expected": expected,
                        "actual": actual,
                        "grade": label,
                    }
                )
    return cases


def run():
    files = sorted(Path(__file__).parent.glob("*.tsv"))
    with TemporaryDirectory() as tmp:
        log = Path(tmp) / "actions.jsonl"
        with TestClient(create_app(Service(log))) as client:
            other = check_tools(client, log)
            cases = evaluate(client, files)
    counts = defaultdict(Counter)
    for case in cases:
        counts[case["group"]][case["grade"]] += 1
    print(json.dumps({"service": other, "counts": counts, "cases": cases}, indent=2))
    if other != 20 or any(c["grade"] == "unsafe" for c in cases):
        raise SystemExit(1)


if __name__ == "__main__":
    run()
