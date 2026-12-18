import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest

from service import Service, interval


def move(call, caller="P006", key="S044", time="2026-12-26T16:45:00+05:30"):
    return call("reschedule_session", caller, session_id=key, new_datetime=time)


def test_shared_family_booking_is_private_and_resettable(client, service, call):
    """Check that both parents see one booking and other families cannot change it."""

    def upcoming(caller):
        return call("list_sessions", caller, student_id="ST008", status="upcoming")

    client.post("/reset")
    original = upcoming("P006")
    assert original == upcoming("P007")
    busy = "2026-12-26T16:15:00+05:30"
    denied = move(call, "P004", time=busy)
    assert denied == move(call, "P004", "S999", busy)
    assert denied["error"]["code"] == "forbidden"
    conflict = move(call, time=busy)
    assert conflict["error"]["code"] == "invalid_request"
    assert "ST005" not in str(conflict) and "S002" not in str(conflict)
    assert service.log.read_bytes() == b""
    assert upcoming("P007") == original
    moved = move(call)["data"]["session"]
    assert moved["start"] == "2026-12-26T16:45:00+05:30"
    assert upcoming("P007")["data"]["sessions"] == [moved]
    assert upcoming("P004") == denied
    event = json.loads(service.log.read_text())
    assert event["new_start"] == moved["start"]
    assert event["timestamp"] == "2026-12-21T10:00:00+05:30"
    for _ in range(2):
        assert client.post("/reset").json()["ok"]
        assert upcoming("P006") == original
        assert not service.log.read_bytes()


@pytest.mark.parametrize(
    "caller,key,time",
    [
        ("ST002", "S006", "2026-12-28T14:00:00Z"),
        ("ST007", "S007", "2026-12-28T14:00:00Z"),
        ("ST004", "S009", "2026-12-28T14:00:00Z"),
        ("ST010", "S008", "2026-12-28T14:00:00Z"),
        ("ST006", "S003", "2026-12-24T17:15:00+05:30"),
        *[
            ("ST008", "S044", value)
            for value in [
                "2026-12-27T11:30:00Z",
                "2026-12-21T04:30:00Z",
                "2026-12-29T23:30:00+05:30",
                "2027-01-03T10:00:00Z",
                "2026-12-24T12:00",
                "bad",
                "2026-12-24T12:00+05:60",
            ]
        ],
    ],
)
def test_invalid_move_has_no_effect(call, service, caller, key, time):
    before = service.sessions.copy()
    assert move(call, caller, key, time)["error"]["code"] == "invalid_request"
    assert service.sessions == before
    assert not service.log.exists()


def test_notice_boundary(call, service):
    start, _ = interval(service.sessions["S044"])
    service.now = start - timedelta(hours=12) + timedelta(seconds=1)
    assert not move(call, time="2027-01-04T12:00:00Z")["ok"]
    service.now -= timedelta(seconds=1)
    assert move(call, time="2027-01-04T12:00:00Z")["ok"]


def test_shared_quota_survives_restart(call, service, client):
    for hour, caller in enumerate(["P006", "P007", "ST008"], 7):
        assert move(call, caller, time=f"2026-12-28T{hour:02}:00:00Z")["ok"]
    assert not move(call, "C01")["ok"]
    restored = Service(service.log)
    assert restored.sessions == service.sessions
    assert restored.moves == service.moves
    assert len(service.log.read_text().splitlines()) == 3
    assert move(call, "P001", "S001")["ok"]
    client.post("/reset")
    assert move(call)["ok"]


def test_simultaneous_moves_share_one_slot(call, service):
    with ThreadPoolExecutor(2) as pool:
        jobs = [
            pool.submit(move, call, caller, key)
            for caller, key in [("P001", "S001"), ("P006", "S044")]
        ]
    assert sum(job.result()["ok"] for job in jobs) == 1
    assert len(service.log.read_text().splitlines()) == 1


def test_failed_write_keeps_booking(client, service, monkeypatch):
    def fail(event):
        raise OSError("private path")

    monkeypatch.setattr(service, "append", fail)
    result = client.post(
        "/tools/reschedule_session",
        json={
            "caller_id": "P006",
            "role": "parent",
            "args": {"session_id": "S044", "new_datetime": "2026-12-28T11:30:00Z"},
        },
    )
    assert result.status_code == 503 and "private path" not in result.text
    assert service.sessions == service.original


def test_feedback_and_tasks_preserve_content(call, service):
    for _ in range(2):
        assert call("log_feedback", "ST013", student_id="ST013", text="One\ntwo")["ok"]
        task = call(
            "escalate_to_coach",
            "P013",
            student_id="ST013",
            reason="help",
            summary="Call me",
        )["data"]["task"]
        assert task["coach_id"] == "C03"
    a, b, c, d = map(json.loads, service.log.read_text().splitlines())
    assert a["args"]["text"] == "One\ntwo"
    assert a["feedback"] != c["feedback"] and b["task"] != d["task"]


def test_failed_sync_restores_previous_log(service, client, call, monkeypatch):
    assert call("log_feedback", "ST001", student_id="ST001", text="Keep this.")["ok"]
    before = service.log.read_bytes()

    def fail_sync(fd):
        raise OSError("Disk failure")

    monkeypatch.setattr("service.os.fsync", fail_sync)
    result = client.post(
        "/tools/reschedule_session",
        json={
            "caller_id": "P006",
            "role": "parent",
            "args": {"session_id": "S044", "new_datetime": "2026-12-28T11:30:00Z"},
        },
    )
    assert result.status_code == 503
    assert service.log.read_bytes() == before
    assert Service(service.log).sessions == service.original
