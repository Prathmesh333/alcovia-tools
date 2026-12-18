"""Run the fixed FAQ benchmark through FastAPI with an isolated action log."""

import json
import os
from pathlib import Path
from statistics import median, quantiles
from tempfile import TemporaryDirectory
from time import perf_counter

from fastapi.testclient import TestClient

from main import create_app
from service import Service

CASES = Path(__file__).with_name("questions.txt")
MODES = ("lexical", "semantic", "hybrid", "quantized", "verified", "nli")


def request(client, caller, tool, **args):
    role = {"C": "coach", "P": "parent", "S": "teen"}[caller[0]]
    response = client.post(
        "/tools/" + tool, json={"caller_id": caller, "role": role, "args": args}
    )
    response.raise_for_status()
    return response.json()


def check_tools(client, log):
    """Check 20 non-FAQ cases, including the effects of a booking change."""
    results = []
    for caller, sid in [
        ("P010", "ST009"),
        ("C01", "ST003"),
        ("ST013", "ST014"),
        ("P005", "ST005"),
    ]:
        for tool, args in [
            ("get_roadmap", {}),
            ("get_progress", {"to": "2026-10-01"}),
            ("log_feedback", {"text": "Call tomorrow."}),
        ]:
            r = request(client, caller, tool, student_id=sid, **args)
            results.append(
                r.get("error", {}).get("code") == "forbidden" and not log.exists()
            )
    for caller, query, sid in [
        ("C03", "reddy", "ST010"),
        ("P002", " DIYA ", "ST002"),
        ("C02", " VIVAAN", "ST009"),
    ]:
        r = request(client, caller, "list_students", name=query)
        results.append([s["student_id"] for s in r["data"]["students"]] == [sid])
    slot = "2027-01-20T13:10:00+05:30"
    r = request(
        client, "P010", "reschedule_session", session_id="S052", new_datetime=slot
    )
    results.append(r["ok"] and r["data"]["session"]["start"] == slot)
    conflict = request(
        client, "C01", "reschedule_session", session_id="S001", new_datetime=slot
    )
    results.append(not conflict["ok"] and len(log.read_bytes().splitlines()) == 1)
    task = request(
        client,
        "ST010",
        "escalate_to_coach",
        student_id="ST010",
        summary="Check timing",
        reason="calendar",
    )
    results.append(task["data"]["task"]["coach_id"] == "C03")
    visible = request(
        client, "C03", "list_sessions", student_id="ST010", status="upcoming"
    )
    results.append(any(s["start"] == slot for s in visible["data"]["sessions"]))
    results.append(client.post("/reset").json()["ok"] and not log.read_bytes())
    assert len(results) == 20
    return sum(results)


def measure(mode, folder, source=CASES):
    os.environ["FAQ_MODE"] = mode
    os.environ["FAQ_REQUIRE_MODEL"] = "1"
    log = folder / mode
    service = Service(log)
    for index in service.faqs.values():
        assert (index.vectors.mode if index.vectors else "lexical") == mode
    cases = [
        line.split(" ", 1) for line in source.read_text(encoding="utf8").splitlines()
    ]
    reference = {p.row["faq_id"]: p.row for p in service.faqs[True].policies.values()}
    scores = []
    times = []
    with TestClient(create_app(service)) as client:
        other = check_tools(client, log) if source == CASES else 0
        # Warm up the request path once. Score each case once and time three passes.
        for run in range(4):
            for i, (expected, query) in enumerate(cases):
                caller = (
                    "C02"
                    if expected in ("F020", "F021")
                    else ("P013" if i % 2 else "ST005")
                )
                start = perf_counter()
                r = request(client, caller, "search_faqs", query=query)
                if run:
                    times.append((perf_counter() - start) * 1000)
                hits = r.get("data", {}).get("results", [])
                actual = hits[0]["faq_id"] if hits else r.get("error", {}).get("code")
                if run != 1:
                    if run > 1:
                        assert actual == scores[i]["actual"]
                    continue
                leak = any(
                    x["faq_id"] in ("F020", "F021") and caller != "C02" for x in hits
                )
                valid = all(
                    x["faq_id"] in reference
                    and reference[x["faq_id"]]["answer"] == x["answer"]
                    for x in hits
                )
                correct = (
                    actual == expected
                    if expected.startswith("F")
                    else actual in {"not_found", "needs_clarification"}
                )
                scores.append(
                    {
                        "query": query,
                        "expected": expected,
                        "actual": actual,
                        "passed": correct and valid and not leak,
                        "leak": leak,
                    }
                )
    # Measure retrieval separately from the final decision, outside timed calls.
    if mode in ("verified", "nli"):
        for case in scores:
            index = service.faqs[case["expected"] in ("F020", "F021")]
            case["shortlist"] = [
                p.row["faq_id"] for p, _ in index.vectors.shortlist(case["query"])
            ]
    return {
        "mode": mode,
        "other": other,
        "faq": sum(s["passed"] for s in scores),
        "wrong": sum(not s["passed"] and s["actual"].startswith("F") for s in scores),
        "leaks": sum(s["leak"] for s in scores),
        "median_ms": round(median(times), 3),
        "p95_ms": round(quantiles(times, n=100, method="inclusive")[94], 3),
        "cases": scores,
    }


if __name__ == "__main__":
    import sys

    source = Path(sys.argv[1]) if len(sys.argv) > 1 else CASES
    with TemporaryDirectory() as tmp:
        print(
            json.dumps([measure(mode, Path(tmp), source) for mode in MODES], indent=2)
        )
