"""Exercise the HTTP contract with cases outside sample_calls.json."""

import json
import shutil

import pytest
from fastapi.testclient import TestClient

from main import create_app
from service import DATA, Service


@pytest.mark.parametrize(
    "body",
    [
        b"\xff",
        b'{"role":"parent","caller_id":"P001","caller_id":"P002","args":{}}',
        b'{"role":"parent","caller_id":"P001","args":{"student_id":"ST002","student_id":"ST001","text":"Hi"}}',
        b'{"role":"parent","caller_id":"P001","args":{"student_id":"ST001","text":"Hi"},"args":{"student_id":"ST001","text":"Bye"}}',
    ],
)
def test_invalid_json_never_selects_a_caller_or_writes(client, service, body):
    for tool in ("list_students", "log_feedback"):
        response = client.post(
            "/tools/" + tool, content=body, headers={"Content-Type": "application/json"}
        )
        assert response.json()["error"]["code"] == "invalid_request"
    assert not service.log.exists()


def test_one_sided_relationship_cannot_grant_access(tmp_path):
    folder = tmp_path / "data"
    shutil.copytree(DATA, folder)
    path = folder / "parents.json"
    parents = json.loads(path.read_text())
    parents[0]["student_ids"] = ["ST002"]
    path.write_text(json.dumps(parents))
    with TestClient(create_app(Service(tmp_path / "test.log", folder))) as client:
        req = {"caller_id": "P001", "role": "parent", "args": {}}
        assert (
            client.post("/tools/list_students", json=req).json()["data"]["students"]
            == []
        )
        for sid in ("ST001", "ST002"):
            req["args"] = {"student_id": sid}
            assert (
                client.post("/tools/get_roadmap", json=req).json()["error"]["code"]
                == "forbidden"
            )


def test_valid_destination_does_not_override_access(call, service):
    refused = []
    for key in ("S044", "S999", "S007", "S009"):
        refused.append(
            call(
                "reschedule_session",
                "P001",
                session_id=key,
                new_datetime="2026-12-28T08:00:00Z",
            )
        )
    assert all(r == refused[0] for r in refused)
    assert refused[0]["error"]["code"] == "forbidden"
    assert not service.log.exists()


def test_quota_counts_successful_moves_across_sessions(call, service, client):
    def move(key, hour):
        return call(
            "reschedule_session",
            "P004",
            session_id=key,
            new_datetime=f"2026-12-28T{hour}:00:00Z",
        )

    assert move("S003", 10)["ok"]
    assert not move("S004", 10)["ok"]
    assert move("S004", 11)["ok"]
    assert move("S036", 12)["ok"]
    before = service.log.read_bytes()
    assert not move("S003", 13)["ok"]
    assert service.log.read_bytes() == before
    assert move("S002", 13)["ok"]
    assert client.post("/reset").json()["ok"]
    assert move("S003", 13)["ok"]


def test_restart_keeps_the_current_time_and_releases_the_old_slot(call, service):
    assert call(
        "reschedule_session",
        "P006",
        session_id="S044",
        new_datetime="2026-12-28T08:00:00Z",
    )["ok"]
    with TestClient(create_app(Service(service.log))) as api:
        req = {
            "caller_id": "P001",
            "role": "parent",
            "args": {"session_id": "S001", "new_datetime": "2026-12-28T13:31:00+05:30"},
        }
        assert not api.post("/tools/reschedule_session", json=req).json()["ok"]
        req["args"]["new_datetime"] = "2026-12-27T17:00:00+05:30"
        assert api.post("/tools/reschedule_session", json=req).json()["ok"]
    assert len(service.log.read_bytes().splitlines()) == 2


@pytest.mark.parametrize(
    "query",
    [
        "Can I move to London?",
        "winter weather",
        "WhatsApp number",
        "Can I transfer data to a new phone?",
        "My mentor missed the train",
        "How can I update my payment details?",
        "When is the next workshop venue announced?",
        "How can I download a certificate?",
        "Can I miss a workshop?",
        "Can I get a refund and change mentor?",
        "Can I reschedule and get a refund?",
    ],
)
def test_one_keyword_is_not_an_answer(call, query):
    result = call("search_faqs", "P001", query=query)
    assert result.get("error", {}).get("code") in {
        "not_found",
        "needs_clarification",
    }, result


@pytest.mark.parametrize(
    "query,expected",
    [
        ("How long are coach check-ins?", "F004"),
        ("Can I change the date of my appointment?", "F017"),
        ("When are there no sessions?", "F016"),
        ("How long can I pause the program?", "F011"),
        ("What is the notice period for moving a session?", "F017"),
        ("How many reschedules per month?", "F017"),
        ("How often do parents receive written progress reports?", "F007"),
        ("Can I pay in quarterly installments?", "F014"),
        ("When can I reach support on WhatsApp?", "F022"),
        ("Can I have a different mentor?", "F010"),
    ],
)
def test_policy_wording(call, query, expected):
    result = call("search_faqs", "P001", query=query)
    assert result["ok"], result
    assert result["data"]["results"][0]["faq_id"] == expected
