"""Replay the original 20 service checks against an isolated application."""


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
    results.append(
        conflict.get("error", {}).get("code") == "invalid_request"
        and len(log.read_bytes().splitlines()) == 1
    )
    task = request(
        client,
        "ST010",
        "escalate_to_coach",
        student_id="ST010",
        summary="Check timing",
        reason="calendar",
    )
    results.append(
        task["data"]["task"]["coach_id"] == "C03"
        and len(log.read_bytes().splitlines()) == 2
    )
    visible = request(
        client, "C03", "list_sessions", student_id="ST010", status="upcoming"
    )
    results.append(
        any(
            s["session_id"] == "S052" and s["start"] == slot
            for s in visible["data"]["sessions"]
        )
    )
    results.append(client.post("/reset").json()["ok"] and not log.read_bytes())
    assert len(results) == 20
    return sum(results)
